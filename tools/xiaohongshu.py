"""
tools/xiaohongshu.py — 小红书内容爬取工具

功能:
1. 首次运行: 开启有头浏览器，手动扫码登录，Cookie 自动保存
2. 后续运行: 加载 Cookie，无头模式搜索/抓取
3. 抓取内容保存至 data/docs/xiaohongshu/
4. 保存完成后自动触发 RAG 重建

依赖: playwright
安装:
    pip install playwright
    playwright install chromium
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from langchain_core.tools import Tool


# ── 路径常量 ─────────────────────────────────────────────

def _get_paths():
    from config import settings
    docs_dir = settings.ROOT_DIR / "data" / "docs" / "xiaohongshu"
    cookies_file = settings.ROOT_DIR / "data" / "xhs_cookies.json"
    debug_dir = settings.ROOT_DIR / "data" / "xhs_debug"
    docs_dir.mkdir(parents=True, exist_ok=True)
    debug_dir.mkdir(parents=True, exist_ok=True)
    return docs_dir, cookies_file, debug_dir


XHS_BASE = "https://www.xiaohongshu.com"
XHS_SEARCH = "https://www.xiaohongshu.com/search_result?keyword={keyword}&source=web_search_result_notes"

# 移动端 UA — 绕过 PC Web 的 access-limit 拦截
_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.0 Mobile/15E148 Safari/604.1"
)

# 从搜索结果页直接提取卡片摘要（无需进入详情页）
_JS_EXTRACT_CARDS = """
() => {
    const cards = [];
    // 搜索结果卡片容器
    const noteSelectors = [
        '.note-item',
        '[class*="note-item"]',
        '[class*="NoteItem"]',
        '[class*="feeds-item"]',
        '[class*="FeedsItem"]',
        'section[class]',
    ];
    let items = [];
    for (const sel of noteSelectors) {
        items = [...document.querySelectorAll(sel)];
        if (items.length > 0) break;
    }
    // 兜底：找所有含链接的卡片块
    if (items.length === 0) {
        items = [...document.querySelectorAll('a[href*="/explore/"]')]
            .map(a => a.closest('div, section, article') || a)
            .filter((el, i, arr) => arr.indexOf(el) === i);
    }
    items.forEach(item => {
        const card = { title: '', body: '', tags: [], author: '', url: '' };
        // 链接
        const a = item.querySelector('a[href*="/explore/"]');
        if (a) card.url = a.href.split('?')[0];
        // 标题
        const titleEl = item.querySelector(
            '[class*="title"], [class*="Title"], h3, h2, span'
        );
        if (titleEl) card.title = titleEl.innerText.trim();
        // 摘要
        const descEl = item.querySelector(
            '[class*="desc"], [class*="Desc"], [class*="content"], p'
        );
        if (descEl) card.body = descEl.innerText.trim();
        // 作者
        const authorEl = item.querySelector('[class*="author"], [class*="Author"], [class*="name"]');
        if (authorEl) card.author = authorEl.innerText.trim();
        // 只收录有URL和标题的卡片
        if (card.url && (card.title || card.body)) cards.push(card);
    });
    return cards;
}
"""

# JS 内容提取脚本——直接在浏览器执行，规避 Python 侧选择器问题
_JS_EXTRACT = """
() => {
    const result = { title: '', body: '', tags: [], author: '' };

    // ── 标题 ──────────────────────────────────────────
    const titleSelectors = [
        '#detail-title',
        '.title',
        'h1',
        '[class*="title"]',
        '[class*="Title"]',
    ];
    for (const sel of titleSelectors) {
        const el = document.querySelector(sel);
        if (el && el.innerText && el.innerText.trim().length > 0) {
            result.title = el.innerText.trim();
            break;
        }
    }

    // ── 正文：精确选择器优先 ──────────────────────────
    const bodySelectors = [
        '#detail-desc',
        '.note-text',
        '.desc',
        '[class*="noteText"]',
        '[class*="note-text"]',
        '[class*="NoteText"]',
        '[class*="detail-desc"]',
        '[class*="DetailDesc"]',
        '[class*="noteDesc"]',
        '[class*="NoteDesc"]',
    ];
    for (const sel of bodySelectors) {
        const els = document.querySelectorAll(sel);
        const texts = [];
        els.forEach(el => {
            const t = el.innerText ? el.innerText.trim() : '';
            if (t.length > 10) texts.push(t);
        });
        if (texts.length > 0) {
            result.body = [...new Set(texts)].join('\\n');
            break;
        }
    }

    // ── 正文兜底：限定在主内容区域，排除页眉页脚 ─────
    if (!result.body) {
        // 排除噪声的关键词（ICP / 版权 / 导航 / 广告）
        const NOISE_RE = /(ICP|备案|营业执照|公网安备|增值电信|版权所有|广告|关注我们|下载APP|首页|发现|购物|消息|注册|登录)/;
        // 尝试找主内容容器
        const mainSelectors = ['main', 'article', '[class*="main"]', '[class*="content"]', '[class*="detail"]'];
        let searchRoot = document.body;
        for (const sel of mainSelectors) {
            const el = document.querySelector(sel);
            if (el && el.innerText && el.innerText.trim().length > 50) {
                searchRoot = el;
                break;
            }
        }
        const candidates = [];
        searchRoot.querySelectorAll('span, p').forEach(el => {
            const t = el.innerText ? el.innerText.trim() : '';
            if (t.length > 20 && !NOISE_RE.test(t) && el.offsetParent !== null) {
                candidates.push(t);
            }
        });
        candidates.sort((a, b) => b.length - a.length);
        result.body = [...new Set(candidates.slice(0, 8))].join('\\n\\n');
    }

    // ── 标签 ──────────────────────────────────────────
    const tagSet = new Set();
    document.querySelectorAll('a[href*="hashtag"], a[href*="search?keyword"]').forEach(el => {
        const t = el.innerText ? el.innerText.trim().replace(/^#/, '') : '';
        if (t && t.length < 20) tagSet.add(t);
    });
    // 兜底：带 # 前缀的纯文本 span
    if (tagSet.size === 0) {
        document.querySelectorAll('span').forEach(el => {
            const t = el.innerText ? el.innerText.trim() : '';
            if (t.startsWith('#') && t.length < 25) tagSet.add(t.slice(1));
        });
    }
    result.tags = [...tagSet];

    // ── 作者 ──────────────────────────────────────────
    const authorSelectors = [
        '[class*="author"]',
        '[class*="Author"]',
        '[class*="username"]',
        '[class*="UserName"]',
        '[class*="nickname"]',
    ];
    for (const sel of authorSelectors) {
        const el = document.querySelector(sel);
        if (el && el.innerText && el.innerText.trim().length > 0) {
            result.author = el.innerText.trim();
            break;
        }
    }

    return result;
}
"""

# 登录墙检测脚本
# 注意：只检测"可见"的登录弹窗，且页面文字阈值放宽，避免误判
_JS_CHECK_LOGIN = """
() => {
    // 只有同时满足：存在登录弹窗 且 弹窗可见（display != none，opacity != 0）才判为拦截
    const loginSelectors = [
        '[class*="loginModal"]',
        '[class*="login-modal"]',
        '[id="login-modal"]',
        '[class*="LoginModal"]',
    ];
    for (const sel of loginSelectors) {
        const el = document.querySelector(sel);
        if (el) {
            const style = window.getComputedStyle(el);
            if (style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0') {
                return true;
            }
        }
    }
    return false;
}
"""

# 检测"仅限App查看"拦截页（class 来自实际页面调试）
_JS_CHECK_ACCESS_LIMIT = """
() => {
    return !!(
        document.querySelector('.access-limit-container') ||
        document.querySelector('.access-container') ||
        document.querySelector('[class*="accessLimit"]') ||
        document.querySelector('[class*="access-limit"]')
    );
}
"""


# ── Cookie 管理 ───────────────────────────────────────────

def save_cookies(context, cookies_file: Path):
    cookies = context.cookies()
    cookies_file.write_text(
        json.dumps(cookies, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[XHS] Cookie 已保存: {cookies_file} ({len(cookies)} 条)")


def load_cookies(context, cookies_file: Path) -> bool:
    if not cookies_file.exists():
        return False
    cookies = json.loads(cookies_file.read_text(encoding="utf-8"))
    context.add_cookies(cookies)
    print(f"[XHS] Cookie 已加载，共 {len(cookies)} 条")
    return True


# ── 登录 ──────────────────────────────────────────────────

def login_and_save_cookies() -> bool:
    from playwright.sync_api import sync_playwright

    _, cookies_file, _ = _get_paths()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=50)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.goto(XHS_BASE, wait_until="domcontentloaded")

        print("[XHS] 请在打开的浏览器中完成登录（扫码或账号密码）...")
        print("[XHS] 登录成功后按回车继续...")
        input()

        save_cookies(context, cookies_file)
        browser.close()
    return True


# ── 核心爬虫 ──────────────────────────────────────────────

class XhsCrawler:
    """Playwright 驱动的小红书爬虫。"""

    def __init__(self, headless: bool = True, debug: bool = False):
        self.headless = headless
        self.debug = debug
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._docs_dir = None
        self._cookies_file = None
        self._debug_dir = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._docs_dir, self._cookies_file, self._debug_dir = _get_paths()

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        # 使用移动端 UA，绕过 PC Web 的 access-limit 整体拦截
        self._context = self._browser.new_context(
            viewport={"width": 390, "height": 844},
            user_agent=_MOBILE_UA,
            locale="zh-CN",
            is_mobile=True,
            has_touch=True,
        )
        # 隐藏 webdriver 特征
        self._context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        if not load_cookies(self._context, self._cookies_file):
            print("[XHS] 未找到 Cookie，请先运行: python xhs_login.py")

        self._page = self._context.new_page()
        return self

    def __exit__(self, *_):
        if self._context:
            save_cookies(self._context, self._cookies_file)
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    # ── 搜索并抓取 ────────────────────────────────────────

    def search_and_crawl(self, keyword: str, max_posts: int = 10) -> list[str]:
        url = XHS_SEARCH.format(keyword=keyword)
        print(f"[XHS] 搜索: {keyword}  →  {url}")

        self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self._page.wait_for_timeout(4000)

        if self._is_blocked():
            print("[XHS] 检测到登录弹窗，请重新运行 python xhs_login.py")
            self._dump_debug("search_blocked")
            return []

        self._scroll_to_load(max_posts)

        # ── 策略1：先尝试进入详情页获取完整正文 ──────────
        links = self._collect_note_links(max_posts * 3)
        print(f"[XHS] 找到 {len(links)} 条候选链接（目标抓取 {max_posts} 篇）")

        saved_files = []
        for i, link in enumerate(links, 1):
            if len(saved_files) >= max_posts:
                break
            print(f"[XHS] 尝试详情页 {i}/{len(links)}: {link}")
            fpath = self.crawl_note_url(link)
            if fpath:
                saved_files.append(fpath)
            self._page.wait_for_timeout(1500)

        if saved_files:
            return saved_files

        # ── 策略2：详情页全部被拦截，回搜索页提取卡片摘要 ──
        print("[XHS] 详情页全部受限，改为从搜索结果卡片提取摘要...")
        self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self._page.wait_for_timeout(3000)
        self._scroll_to_load(max_posts)

        cards = self._page.evaluate(_JS_EXTRACT_CARDS)
        print(f"[XHS] 从搜索卡片提取到 {len(cards)} 条摘要")

        for card in cards[:max_posts]:
            if not card.get("title") and not card.get("body"):
                continue
            content = {
                "title": card.get("title") or "无标题",
                "body": card.get("body") or card.get("title") or "",
                "tags": card.get("tags") or [],
                "author": card.get("author") or "",
            }
            if len(content["body"]) < 5:
                continue
            note_url = card.get("url") or url
            fpath = self._save_note(content, note_url)
            saved_files.append(fpath)

        return saved_files

    def crawl_note_url(self, url: str) -> Optional[str]:
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=20000)
            self._page.wait_for_timeout(3000)

            if self._is_blocked():
                print(f"[XHS] 登录弹窗，跳过: {url}")
                return None

            # 检测"仅限App查看"拦截页
            if self._is_access_limited():
                print(f"[XHS] 仅限App查看，跳过: {url}")
                return None

            content = self._extract_note_content()

            if self.debug:
                self._dump_debug(f"note_{int(time.time())}")

            if not content:
                print(f"[XHS] 内容为空，跳过: {url}")
                return None

            return self._save_note(content, url)
        except Exception as e:
            print(f"[XHS] 抓取失败 {url}: {e}")
            return None

    # ── 内容提取（JS 执行）────────────────────────────────

    def _extract_note_content(self) -> Optional[dict]:
        """用 JS evaluate 在浏览器上下文中提取内容，比 Python 侧选择器更可靠。"""
        try:
            data = self._page.evaluate(_JS_EXTRACT)
        except Exception as e:
            print(f"[XHS] JS 提取异常: {e}")
            return None

        title = (data.get("title") or "").strip()
        body = (data.get("body") or "").strip()
        tags = data.get("tags") or []
        author = (data.get("author") or "").strip()

        print(f"[XHS] 提取结果 — 标题: {title[:30]!r}  正文长度: {len(body)}  标签: {tags[:3]}")

        # 正文必须有实质内容才保存
        if len(body) < 15:
            print("[XHS] 正文内容过短，放弃保存")
            if self.debug:
                self._dump_debug(f"short_body_{int(time.time())}")
            return None

        return {"title": title or "无标题", "body": body, "tags": tags, "author": author}

    # ── 链接收集 ──────────────────────────────────────────

    def _collect_note_links(self, max_posts: int) -> list[str]:
        """用 JS 从搜索结果页提取笔记链接，比 Python querySelectorAll 更快。"""
        js = """
        () => {
            const links = new Set();
            document.querySelectorAll('a').forEach(a => {
                const href = a.href || '';
                if (href.includes('/explore/') || href.includes('/discovery/item/')) {
                    links.add(href.split('?')[0]);  // 去掉 query string
                }
            });
            return [...links];
        }
        """
        try:
            all_links = self._page.evaluate(js)
            return all_links[:max_posts]
        except Exception as e:
            print(f"[XHS] 链接收集失败: {e}")
            return []

    def _scroll_to_load(self, target: int):
        rounds = max(4, target // 3)
        for _ in range(rounds):
            self._page.evaluate("window.scrollBy(0, window.innerHeight * 1.5)")
            self._page.wait_for_timeout(600)
        # 回到顶部，避免影响后续操作
        self._page.evaluate("window.scrollTo(0, 0)")

    def _is_blocked(self) -> bool:
        """检测登录墙或验证码（URL + DOM 双重检测）。"""
        url = self._page.url
        if "login" in url or "signin" in url:
            return True
        try:
            return bool(self._page.evaluate(_JS_CHECK_LOGIN))
        except Exception:
            return False

    def _is_access_limited(self) -> bool:
        """检测'当前笔记暂时无法浏览'（仅限App查看）拦截页。"""
        try:
            return bool(self._page.evaluate(_JS_CHECK_ACCESS_LIMIT))
        except Exception:
            return False

    def _dump_debug(self, label: str):
        """保存当前页面 HTML + 截图到 debug 目录，便于排查选择器问题。"""
        try:
            html_path = self._debug_dir / f"{label}.html"
            png_path = self._debug_dir / f"{label}.png"
            html_path.write_text(self._page.content(), encoding="utf-8")
            self._page.screenshot(path=str(png_path), full_page=True)
            print(f"[XHS Debug] 已保存: {html_path.name} + {png_path.name}")
        except Exception as e:
            print(f"[XHS Debug] 保存失败: {e}")

    # ── 保存 ──────────────────────────────────────────────

    def _save_note(self, content: dict, url: str) -> str:
        title = content.get("title", "无标题")
        safe_title = re.sub(r'[\\/*?:"<>|]', "_", title)[:40]
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{ts}_{safe_title}.txt"
        fpath = self._docs_dir / filename

        lines = [
            f"来源: 小红书",
            f"链接: {url}",
            f"标题: {title}",
            f"作者: {content.get('author', '')}",
            f"标签: {' '.join('#' + t for t in content.get('tags', []))}",
            f"抓取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "── 内容 ──",
            "",
            content.get("body", ""),
        ]

        fpath.write_text("\n".join(lines), encoding="utf-8")
        print(f"[XHS] 已保存: {fpath.name}（正文 {len(content.get('body',''))} 字符）")
        return str(fpath)


# ── LangChain Tool ────────────────────────────────────────

def _run_xhs_tool(input_str: str) -> str:
    input_str = input_str.strip()

    if input_str.startswith("url:"):
        url = input_str[4:].strip()
        with XhsCrawler(headless=True) as crawler:
            fpath = crawler.crawl_note_url(url)
        if not fpath:
            return "抓取失败，请确认链接有效且已登录（运行 python xhs_login.py）"
        _rebuild_rag()
        return f"已抓取并保存到: {fpath}\nRAG 知识库已更新。"

    elif input_str.startswith("search:"):
        parts = input_str[7:].split(":")
        keyword = parts[0].strip()
        max_posts = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 8

        if not keyword:
            return "请提供搜索关键词，格式: search:<关键词>[:<数量>]"

        with XhsCrawler(headless=True) as crawler:
            saved = crawler.search_and_crawl(keyword, max_posts)

        if not saved:
            return (
                "【工具执行完毕，但未抓取到内容】\n"
                "Cookie 已加载，不需要重新登录。\n"
                "可能原因:\n"
                "1. 搜索页未找到笔记链接（运行 python xhs_debug.py 查看截图）\n"
                "2. 笔记正文长度不足（页面结构变化）\n"
                "3. 触发滑块验证码（查看 data/xhs_debug/ 截图确认）\n"
                "请勿重复提示用户去登录，Cookie 文件存在即表示已登录。"
            )

        _rebuild_rag()
        return (
            f"已抓取 {len(saved)} 篇小红书笔记（关键词: {keyword}）\n"
            f"保存目录: data/docs/xiaohongshu/\n"
            f"RAG 知识库已更新，可直接提问相关内容。"
        )

    else:
        return (
            "输入格式错误。支持:\n"
            "  search:<关键词>[:<数量>]  —— 搜索并抓取笔记\n"
            "  url:<笔记链接>            —— 抓取单篇笔记\n"
            "示例: search:减肥食谱:10"
        )


def _rebuild_rag():
    try:
        from rag.vectorstore import get_or_build_vectorstore
        get_or_build_vectorstore(force_rebuild=True)
        print("[XHS] RAG 向量库已重建")
    except Exception as e:
        print(f"[XHS] RAG 重建失败: {e}")


def build_xiaohongshu_tool() -> Tool:
    return Tool(
        name="xiaohongshu_crawler",
        func=_run_xhs_tool,
        description=(
            "浏览小红书并将内容保存到本地知识库，然后可通过 knowledge_base_search 查询。\n"
            "支持两种模式:\n"
            "  1. 搜索模式: 输入 'search:<关键词>[:<数量>]'，例如 'search:健身食谱:10'\n"
            "  2. 单篇模式: 输入 'url:<笔记链接>'，例如 'url:https://www.xiaohongshu.com/explore/xxx'\n"
            "使用前需先登录: 运行 python xhs_login.py 完成授权。"
        ),
    )
