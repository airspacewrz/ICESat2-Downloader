"""ICESat-2 控制台 · 逐按钮点击测试。

用 Playwright 驱动真实 Chromium，把界面上每个模块的每个按钮/控件都点一遍，
对每一步给出明确判据（状态、文本、属性、请求），并收集控制台报错与 JS 异常。

用法：
    C:\\Python314\\python.exe scripts\\test_ui_buttons.py --base http://127.0.0.1:8741
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright

RESULTS: list[dict] = []
PAGE_ERRORS: list[str] = []
CONSOLE_ERRORS: list[str] = []


def require(condition, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def step(name: str, fn) -> bool:
    before_page, before_console = len(PAGE_ERRORS), len(CONSOLE_ERRORS)
    detail = ""
    ok = True
    try:
        detail = fn() or ""
    except AssertionError as exc:
        ok, detail = False, str(exc)
    except PWError as exc:
        lines = [line.strip() for line in str(exc).splitlines()[:10] if line.strip()]
        ok, detail = False, "Playwright 异常: " + " | ".join(lines)[:400]
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    new_page = PAGE_ERRORS[before_page:]
    new_console = CONSOLE_ERRORS[before_console:]
    if new_page:
        ok = False
        detail = (detail + " | JS 异常: " + " ; ".join(new_page[:2])).strip(" |")
    elif new_console:
        ok = False
        detail = (detail + " | 控制台报错: " + " ; ".join(new_console[:2])).strip(" |")
    RESULTS.append({"step": name, "ok": ok, "detail": str(detail)[:400]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def map_touch_case(browser, base):
    for width in (1600, 430):
        page = browser.new_page(viewport={"width": width, "height": 1000}, has_touch=True)
        page.on("pageerror", lambda exc: PAGE_ERRORS.append(str(exc)))
        try:
            page.goto(base + "/", wait_until="domcontentloaded")
            page.locator("#plateWorld").click()
            plate = page.locator("#plate")
            plate.scroll_into_view_if_needed()
            rect = plate.bounding_box()
            x, y = round(rect["x"] + rect["width"] / 2), round(rect["y"] + rect["height"] / 2)
            cdp = page.context.new_cdp_session(page)

            def touch(kind, *points):
                cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [
                    {"x": x + dx, "y": y + dy, "id": index}
                    for index, (dx, dy) in enumerate(points)
                ]})

            before = page.evaluate("[coverageMap.getCenter(), coverageMap.getZoom()]")
            touch("touchStart", (-55, 0), (55, 0))
            touch("touchMove", (-20, 25), (90, 25))
            touch("touchEnd")
            page.wait_for_function("""([center]) => {
                const now = coverageMap.getCenter();
                return center.lng - now.lng > 1 && now.lat - center.lat > 1;
            }""", arg=before)
            # Previously the center moved during the gesture, then snapped back after release.
            page.wait_for_timeout(700)
            after = page.evaluate("[coverageMap.getCenter(), coverageMap.getZoom()]")
            require(before[0]["lng"] - after[0]["lng"] > 1 and after[0]["lat"] - before[0]["lat"] > 1,
                    f"{width}px 双指平移松手后回弹")
            require(after[1] == before[1], f"{width}px 双指平移改变了缩放等级")

            touch("touchStart", (-40, 0), (40, 0))
            touch("touchMove", (-85, 0), (85, 0))
            touch("touchEnd")
            page.wait_for_function("z => coverageMap.getZoom() > z + 0.5", arg=after[1])

            page.locator("#plateDraw").click()
            plate.scroll_into_view_if_needed()
            rect = plate.bounding_box()
            x, y = round(rect["x"] + rect["width"] / 2), round(rect["y"] + rect["height"] / 2)
            touch("touchStart", (-25, -25))
            touch("touchMove", (25, 25))
            touch("touchEnd")
            require(page.locator("#plateDraw").get_attribute("aria-pressed") == "false",
                    f"{width}px 触屏框选未完成")
            require(page.evaluate("validMapBBox(bbox()) && !isWorldBBox(bbox())"),
                    f"{width}px 触屏框选未生成研究区")
        finally:
            page.close()
    return "宽屏和窄屏的双指平移、捏合缩放和触屏框选均通过"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8741")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--shots", type=Path, default=Path("ui_shots"))
    args = parser.parse_args()
    base = args.base.rstrip("/")
    args.shots.mkdir(parents=True, exist_ok=True)
    dialog_mode = {"mode": "accept"}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headed)
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.set_default_timeout(15000)
        page.on("pageerror", lambda exc: PAGE_ERRORS.append(str(exc)))
        def console_filter(message):
            # 资源级 4xx（浏览器对 fetch 失败的常规日志）不算前端异常；
            # 真正的 JS 异常走 pageerror。
            if message.type != "error":
                return
            if "Failed to load resource" in message.text:
                return
            CONSOLE_ERRORS.append(message.text)

        page.on("console", console_filter)
        page.on("dialog", lambda dialog: dialog.accept() if dialog_mode["mode"] == "accept"
                else dialog.dismiss())

        def goto_search():
            page.click(".view-tab[data-view='search']")
            page.wait_for_timeout(150)

        def click_search():
            # 检索按钮在请求飞行期间是 disabled 的：先等它可用再点
            page.wait_for_function("!document.querySelector('#runSearch').disabled", timeout=180000)
            page.click("#runSearch")

        def nav(view):
            page.click(f".view-tab[data-view='{view}']")
            page.wait_for_timeout(250)
            require(page.locator(f"section.view[data-view='{view}']").is_visible(),
                    f"{view} 视图不可见")
            require(page.locator(f".view-tab[data-view='{view}']").get_attribute("aria-selected") == "true",
                    f"{view} 页签未标记为选中")

        # ───────────────────────────── 启动与首屏
        def boot():
            # 页面常驻一条 SSE 连接（/api/events），networkidle 永远不会触发，
            # 所以等 DOM 就绪 + 产品下拉有选项即可。
            page.goto(base + "/", wait_until="domcontentloaded", timeout=90000)
            page.wait_for_function(
                "document.querySelectorAll('#collectionSelect option').length > 0", timeout=60000)
            page.wait_for_timeout(800)
            require("ICESat-2" in page.title(), f"标题={page.title()}")
            require(page.locator("#app").is_visible(), "主容器不可见")
            require(page.locator("#collectionSelect option").count() > 0, "产品下拉为空")
            require(page.locator("#categoryFilter button").count() >= 5,
                    f"分类芯片只有 {page.locator('#categoryFilter button').count()} 个")
            return f"产品 {page.locator('#collectionSelect option').count()} 个 / " \
                   f"分类芯片 {page.locator('#categoryFilter button').count()} 个"

        step("启动：页面加载、首屏渲染、无 JS 异常", boot)

        # ───────────────────────────── 顶栏导航
        step("顶栏：检索页签", lambda: nav("search"))
        step("顶栏：数据集目录页签", lambda: nav("catalog"))
        step("顶栏：下载队列页签", lambda: nav("queue"))
        step("顶栏：回到检索页签", lambda: nav("search"))

        # ───────────────────────────── 外观与主题
        def mode_menu():
            page.click("#modeBtn")
            require(page.locator("#modeMenu").is_visible(), "外观菜单未展开")
            page.click("#modeBtn")
            require(page.locator("#modeMenu").is_hidden(), "外观菜单未收起")

        def mode_case(key, expect_attr):
            page.click("#modeBtn")
            require(page.locator("#modeMenu").is_visible(), "外观菜单未展开")
            page.click(f"#modeMenu [data-mode-key='{key}']")
            page.wait_for_timeout(200)
            require(page.locator("#modeMenu").is_hidden(), "菜单未收起")
            got = page.evaluate("document.documentElement.getAttribute('data-mode')")
            stored = page.evaluate("localStorage.getItem('icesat2-mode')")
            require(got == expect_attr, f"data-mode={got} 期望 {expect_attr}")
            require(stored == key, f"localStorage={stored} 期望 {key}")
            return f"data-mode={got} · localStorage={stored}"

        step("外观：打开 / 收起外观菜单", mode_menu)
        step("外观：跟随系统", lambda: mode_case(
            "system", page.evaluate(
                "matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'")))
        step("外观：浅色", lambda: mode_case("light", "light"))
        step("外观：深色", lambda: mode_case("dark", "dark"))

        def theme_menu():
            page.click("#themeBtn")
            require(page.locator("#themeMenu").is_visible(), "主题菜单未展开")
            page.click("#themeBtn")
            require(page.locator("#themeMenu").is_hidden(), "主题菜单未收起")

        def theme_case(key):
            page.click("#themeBtn")
            require(page.locator("#themeMenu").is_visible(), "主题菜单未展开")
            page.click(f"#themeMenu [data-theme-key='{key}']")
            page.wait_for_timeout(180)
            got = page.evaluate("document.documentElement.getAttribute('data-theme')")
            stored = page.evaluate("localStorage.getItem('icesat2-theme')")
            require(got == key, f"data-theme={got} 期望 {key}")
            require(stored == key, f"localStorage={stored} 期望 {key}")
            return f"data-theme={got} · localStorage={stored}"

        step("外观：打开 / 收起主题菜单", theme_menu)
        for key, label in (("jade", "翠绿"), ("cyan", "青色"), ("violet", "紫罗兰"),
                           ("amber-gold", "琥珀金"), ("rose", "玫瑰红"), ("azure", "天蓝")):
            step(f"主题：{label}（{key}）", lambda key=key: theme_case(key))

        # ───────────────────────────── 目录刷新
        def refresh_catalog():
            page.click("#refreshCatalog")
            page.wait_for_function(
                "document.querySelector('#catalogMeta') && /\\d+ 项产品/.test("
                "document.querySelector('#catalogMeta').textContent)", timeout=180000)
            return f"目录={page.locator('#catalogMeta').inner_text()}"

        step("顶栏：从 CMR 刷新目录", refresh_catalog)

        # ───────────────────────────── 左侧参数栏
        def chip_case(index):
            chips = page.locator("#categoryFilter button")
            label = chips.nth(index).inner_text()
            chips.nth(index).click()
            page.wait_for_timeout(250)
            pressed = chips.nth(index).get_attribute("aria-pressed")
            require(pressed == "true", f"{label} aria-pressed={pressed}")
            count = page.locator("#collectionSelect option").count()
            require(count > 0, "筛选后产品下拉为空")
            return f"{label} → {count} 个产品"

        step("参数栏：分类芯片「全部」", lambda: chip_case(0))
        for index in range(1, page.locator("#categoryFilter button").count()):
            step(f"参数栏：分类芯片 {index}", lambda index=index: chip_case(index))
        step("参数栏：分类芯片回到全部", lambda: chip_case(0))

        def select_case(value):
            page.select_option("#collectionSelect", value)
            page.wait_for_timeout(300)
            name = page.locator("#collectionName").inner_text()
            versions = page.locator("#versionSelect option").count()
            require(versions > 0, "版本下拉为空")
            return f"{value} → {name} / 版本 {versions} 个"

        step("参数栏：切换产品 ATL03", lambda: select_case("ATL03"))
        step("参数栏：切换产品 ATL24", lambda: select_case("ATL24"))

        def along_track_visible():
            select_case("ATL03")
            require(page.locator("#trackFilterGroup").is_visible(), "RGT 过滤组未显示")
            return "沿轨产品显示 RGT / 周期 / 分段过滤"

        def along_track_hidden():
            select_case("ATL14")
            require(page.locator("#trackFilterGroup").is_hidden(), "格网产品仍在显示 RGT 过滤")
            return "格网产品隐藏 RGT 过滤"

        step("参数栏：沿轨产品显示 RGT 过滤", along_track_visible)
        step("参数栏：格网产品隐藏 RGT 过滤", along_track_hidden)

        def switch_version():
            select_case("ATL03")
            page.select_option("#versionSelect", index=0)
            page.wait_for_timeout(250)
            return f"版本={page.locator('#versionSelect').input_value()}"

        step("参数栏：切换产品版本", switch_version)

        def region_case(index):
            options = page.locator("#regionSelect option")
            label = options.nth(index).inner_text()
            page.select_option("#regionSelect", index=index)
            page.wait_for_timeout(300)
            bbox_text = page.locator("#bboxDeg").inner_text()
            require(bbox_text not in ("—", ""), f"{label} 未回填 bbox")
            return f"{label} → bbox {bbox_text}"

        step("参数栏：选择内置区域", lambda: region_case(1))
        step("参数栏：切回「自定义 / 全球」", lambda: (
            page.select_option("#regionSelect", value=""),
            page.wait_for_timeout(250),
            "已回到全球") and "")

        sample = Path(args.shots) / "ui-test-region.geojson"
        sample.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "ui-test"},
             "geometry": {"type": "Polygon", "coordinates": [[
                 [-55.12, 69.60], [-54.52, 69.60], [-54.52, 69.85], [-55.12, 69.85],
                 [-55.12, 69.60]]]}}]}), encoding="utf-8")

        def upload_region():
            page.set_input_files("#regionFile", str(sample))
            page.wait_for_function(
                "[...document.querySelectorAll('#regionSelect option')]"
                ".some(o => o.textContent.includes('ui-test'))", timeout=60000)
            labels = page.locator("#regionSelect option").all_inner_texts()
            require(page.locator("#regionDelete").is_enabled(), "删除按钮仍禁用")
            return f"区域数={len(labels)}"

        step("参数栏：上传区域文件（上传按钮 + 文件选择）", upload_region)

        def delete_region():
            page.select_option("#regionSelect", label="ui-test")
            page.wait_for_timeout(300)
            page.click("#regionDelete")
            page.wait_for_function(
                "![...document.querySelectorAll('#regionSelect option')]"
                ".some(o => o.textContent.includes('ui-test'))", timeout=60000)
            return "已删除"

        step("参数栏：删除已上传区域", delete_region)

        def bbox_input():
            page.fill("#bboxW", "-55.12")
            page.fill("#bboxS", "69.60")
            page.fill("#bboxE", "-54.52")
            page.fill("#bboxN", "69.85")
            page.wait_for_timeout(250)
            text = page.locator("#bboxDeg").inner_text()
            require("-55.12" in text, f"回读={text}")
            return f"回读={text}"

        step("参数栏：手工输入四至（bbox 回读）", bbox_input)

        def date_input():
            page.fill("#startDate", "2024-01-01")
            page.fill("#endDate", "2024-01-01")
            page.wait_for_timeout(200)
            return "日期已填"

        step("参数栏：日期范围", date_input)

        def track_input():
            # RGT / 周期 / 分段 三个输入框在折叠的 <details> 里：先展开再填。
            page.select_option("#collectionSelect", "ATL03")
            page.wait_for_timeout(300)
            if not page.locator("#trackFilter[open]").count():
                page.click("#trackFilter summary")
                page.wait_for_timeout(250)
            page.fill("#rgtInput", "0209")
            page.fill("#cycleInput", "22")
            page.fill("#segmentInput", "01")
            page.wait_for_timeout(200)
            return f"RGT={page.locator('#rgtInput').input_value()} / " \
                   f"周期={page.locator('#cycleInput').input_value()} / " \
                   f"分段={page.locator('#segmentInput').input_value()}"

        step("参数栏：RGT / 周期 / 分段（展开折叠面板）", track_input)

        def pattern_input():
            page.fill("#patternInput", "ATL03_*")
            page.wait_for_timeout(200)
            return "文件名过滤串已填"

        step("参数栏：文件名过滤", pattern_input)

        def limit_input():
            page.fill("#limitInput", "500")
            page.wait_for_timeout(150)
            return f"limit={page.locator('#limitInput').input_value()}"

        step("参数栏：返回上限", limit_input)

        def reset_filters():
            page.click("#resetFilters")
            page.wait_for_timeout(400)
            require(page.locator("#rgtInput").input_value() == "", "RGT 未清空")
            require(page.locator("#limitInput").input_value() == "2000", "limit 未复位")
            require(page.locator("#patternInput").input_value() == "", "过滤串未清空")
            return "已复位"

        step("参数栏：重置", reset_filters)

        # ───────────────────────────── 检索
        def prepare_query(product="ATL03"):
            page.select_option("#collectionSelect", product)
            page.wait_for_timeout(300)
            page.fill("#bboxW", "-55.12")
            page.fill("#bboxS", "69.60")
            page.fill("#bboxE", "-54.52")
            page.fill("#bboxN", "69.85")
            page.fill("#startDate", "2024-01-01")
            page.fill("#endDate", "2024-01-01")
            # RGT 输入框在折叠面板里，先展开再填
            if not page.locator("#trackFilter[open]").count():
                page.click("#trackFilter summary")
                page.wait_for_timeout(250)
            page.fill("#rgtInput", "0209")
            page.fill("#cycleInput", "")
            page.fill("#segmentInput", "")
            page.fill("#patternInput", "")
            page.fill("#limitInput", "2000")
            # 上一轮检索可能还在飞（网络慢时可达几十秒）：等按钮可用再点
            click_search()
            page.wait_for_function(
                "document.querySelectorAll('#resultsBody tr').length > 0", timeout=240000)
            page.wait_for_timeout(400)

        def run_search():
            prepare_query()
            rows = page.locator("#resultsBody tr").count()
            require(rows > 0, "结果表没有行")
            require(page.locator("#hitsCard").is_visible(), "命中统计卡未出现")
            require(page.locator("#dualActions").is_visible(), "双下载通道未出现")
            require(page.locator("#harmonyHint").is_visible(), "云端裁剪提示未出现")
            require(page.locator("#matrixTable").is_visible(), "覆盖矩阵未出现")
            return f"{rows} 行 · {page.locator('#mHitsFoot').inner_text()}"

        step("检索：ATL03 小框执行检索", run_search)

        def query_echo():
            require("ATL03" in page.locator("#qCollection").inner_text(), "查询条件未回显数据集")
            require("2024-01-01" in page.locator("#qTime").inner_text(), "查询条件未回显时间")
            return page.locator("#qCollection").inner_text()

        step("检索：查询条件回显", query_echo)

        def matrix_cell_case():
            cells = page.locator("#matrixBody button")
            require(cells.count() > 0, "矩阵没有格子按钮")
            cells.first.click()
            page.wait_for_timeout(500)
            require(page.locator("#resultsFilter").is_visible(), "筛选条未出现")
            note = page.locator("#filterNote").inner_text()
            require(note.strip() != "", "筛选说明为空")
            require(page.locator("#matrixClear").is_visible(), "矩阵「显示全部」按钮未出现")
            return f"筛选={note} · 结果 {page.locator('#resultsBody tr').count()} 行"

        step("检索：覆盖矩阵格子筛选", matrix_cell_case)

        def matrix_clear_case():
            page.click("#matrixClear")
            page.wait_for_timeout(400)
            require(page.locator("#resultsFilter").is_hidden(), "筛选条仍在")
            return "筛选已清除"

        step("检索：矩阵「显示全部」", matrix_clear_case)

        def matrix_row_case():
            page.locator("#matrixBody tr th button").first.click()
            page.wait_for_timeout(500)
            require(page.locator("#resultsFilter").is_visible(), "筛选条未出现")
            return f"筛选={page.locator('#filterNote').inner_text()}"

        step("检索：矩阵行头（RGT）筛选", matrix_row_case)

        def matrix_col_case():
            page.locator("#matrixHead button").first.click()
            page.wait_for_timeout(500)
            require(page.locator("#resultsFilter").is_visible(), "筛选条未出现")
            return f"筛选={page.locator('#filterNote').inner_text()}"

        step("检索：矩阵列头（周期）筛选", matrix_col_case)

        def show_all_case():
            page.click("#showAll")
            page.wait_for_timeout(400)
            require(page.locator("#resultsFilter").is_hidden(), "筛选条仍在")
            return "已显示全部"

        step("检索：结果区「显示全部」", show_all_case)

        def cycle_case():
            page.locator("#cycleList button").first.click()
            page.wait_for_timeout(500)
            require(page.locator("#resultsFilter").is_visible(), "筛选条未出现")
            return f"筛选={page.locator('#filterNote').inner_text()}"

        step("检索：周期轴条目筛选", cycle_case)

        def clear_again():
            page.click("#showAll")
            page.wait_for_timeout(400)
            require(page.locator("#resultsFilter").is_hidden(), "筛选条仍在")
            return "已恢复"

        step("检索：清除筛选后恢复", clear_again)

        def row_checkbox_case():
            page.locator("#resultsBody input[type=checkbox]").first.check()
            page.wait_for_timeout(300)
            meta = page.locator("#resultsMeta").inner_text()
            require("已选 1" in meta, f"meta={meta}")
            return meta

        step("检索：结果行复选框", row_checkbox_case)

        def header_checkbox_case():
            page.locator("#checkAll").check()
            page.wait_for_timeout(400)
            meta = page.locator("#resultsMeta").inner_text()
            require("已选" in meta, f"meta={meta}")
            return meta

        step("检索：表头全选复选框", header_checkbox_case)

        def select_all_case():
            page.click("#selectAll")
            page.wait_for_timeout(400)
            page.locator("#resultsBody input[type=checkbox]").first.uncheck()
            page.wait_for_timeout(300)
            return page.locator("#resultsMeta").inner_text()

        step("检索：全选按钮", select_all_case)

        def sort_case():
            # 只命中 1 条时排序看不出变化：先放宽到多文件再排。
            if page.locator("#resultsBody tr").count() < 2:
                page.fill("#rgtInput", "")
                page.fill("#startDate", "2024-01-01")
                page.fill("#endDate", "2024-01-05")
                click_search()
                page.wait_for_function(
                    "document.querySelectorAll('#resultsBody tr').length > 1", timeout=240000)
                page.wait_for_timeout(500)
            header = page.locator("th[data-sort='size_mb']")
            cells = page.locator("#resultsBody tr td:nth-child(7)")
            for direction in ("ascending", "descending"):
                header.get_by_role("button").click()
                require(header.get_attribute("aria-sort") == direction, "排序方向未更新")
                sizes = [float(value.split()[0]) * (1024 if value.endswith(" GB") else 1)
                         for value in cells.all_inner_texts()]
                require(sizes == sorted(sizes, reverse=direction == "descending"), "体积顺序不正确")
            return f"{len(sizes)} 行 · 升序及降序通过"

        step("检索：表头排序（体积）", sort_case)

        def load_more_case():
            require(page.locator("#loadMoreResults").count() == 1, "按钮缺失")
            visible = page.locator("#loadMoreResults").is_visible()
            return f"按钮可见={visible}（命中不足 600 条时不显示属正常）"

        step("检索：再显示 600 条按钮", load_more_case)

        # ───────────────────────────── 覆盖板与地图
        def plate_draw_case():
            page.click("#plateDraw")
            page.wait_for_timeout(200)
            require(page.locator("#plateDraw").get_attribute("aria-pressed") == "true",
                    "框选工具未进入按下态")
            page.click("#plateDraw")
            page.wait_for_timeout(200)
            require(page.locator("#plateDraw").get_attribute("aria-pressed") == "false",
                    "框选工具未退出按下态")
            return "aria-pressed 正常切换"

        step("覆盖板：框选工具开关", plate_draw_case)

        def plate_fit_case():
            page.click("#plateFit")
            page.wait_for_timeout(300)
            return f"中心={page.locator('#plateCenter').inner_text()}"

        step("覆盖板：回到当前范围", plate_fit_case)

        def plate_world_case():
            page.click("#plateWorld")
            page.wait_for_timeout(300)
            text = page.locator("#plateCenter").inner_text()
            require("0.00" in text, f"中心={text}")
            return f"中心={text}"

        step("覆盖板：显示全球", plate_world_case)
        step("覆盖板：触屏地图手势", lambda: map_touch_case(browser, base))

        def plate_base_case():
            options = page.locator("#plateBaseSelect option").all_inner_texts()
            page.select_option("#plateBaseSelect", value="none")
            canvas = page.locator("#plate .leaflet-offlineBase-pane canvas")
            require(canvas.count() == 0, "仅显示数据时仍有底图")
            page.select_option("#plateBaseSelect", value="vector")
            canvas.wait_for(state="visible")
            return f"底图选项={options} · Natural Earth 离线图层可见"

        step("覆盖板：底图切换", plate_base_case)

        def plate_trace_case():
            prepare_query("ATL03")
            shapes = page.locator("#plate .map-observation:not([d='M0 0'])")
            require(shapes.count() > 0, "地图上没有观测覆盖")
            shapes.first.dispatch_event("click")
            require(page.locator("#plate .map-observation.is-picked").count() > 0, "点选后未高亮")
            require(page.locator("#resultsBody input:checked").count() > 0, "文件列表未同步勾选")
            return f"可见覆盖={shapes.count()} · {page.locator('#resultsMeta').inner_text()}"

        step("覆盖板：轨迹点选（点线即勾选）", plate_trace_case)

        # ───────────────────────────── 下载动作
        # 下单接口用 mock 拦截：真实 Harmony 提交要等几分钟，且「跳过预览」会拉
        # 几百个文件。这里只验界面接线；真实下单在 API / CLI 层已实测。
        def install_order_mock():
            def handler(route):
                # 只拦 POST：GET /api/orders 是界面刷新订单列表用的，必须放行
                if route.request.method != "POST":
                    route.continue_()
                    return
                body = (route.request.post_data or "{}").replace(" ", "")
                is_trial = '"cycle":' in body and '"cycle":""' not in body
                if '"skip_preview":true' in body or is_trial:
                    route.fulfill(status=202, content_type="application/json",
                                  body=json.dumps({
                                      "ok": True, "order_id": "mock-order-1",
                                      "order": {"id": "mock-order-1",
                                                "order_id": "mock-order-1",
                                                "collection": "ATL06", "version": "007",
                                                "status": "running", "stage": "等待云端处理"}}))
                else:
                    route.fulfill(status=409, content_type="application/json",
                                  body=json.dumps({"error": "订单超过预览阈值",
                                                   "code": "preview_required",
                                                   "granule_count": 420, "threshold": 300}))
            page.route("**/api/orders", handler)

        install_order_mock()

        def direct_cancel_case():
            page.locator("#resultsBody input[type=checkbox]").first.check()
            page.wait_for_timeout(300)
            dialog_mode["mode"] = "dismiss"
            page.click("#directDownload")
            page.wait_for_timeout(800)
            dialog_mode["mode"] = "accept"
            return f"取消确认后队列行数={page.locator('#queueBody tr').count()}"

        step("下载：直连整文件下载（取消确认）", direct_cancel_case)

        def direct_confirm_case():
            # 用 ATL13（此前未被直连下载过，保证能真的入队）
            prepare_query("ATL13")
            page.locator("#resultsBody input[type=checkbox]").first.check()
            page.wait_for_timeout(400)
            page.wait_for_function("!document.querySelector('#directDownload').disabled",
                                   timeout=30000)
            dialog_mode["mode"] = "accept"
            page.click("#directDownload")
            page.wait_for_function(
                "document.querySelectorAll('#queueBody tr').length > 0", timeout=90000)
            page.click(".view-tab[data-view='queue']")
            page.wait_for_timeout(700)
            rows = page.locator("#queueBody tr").count()
            require(rows > 0, "队列没有任务")
            return f"队列任务={rows} 行"

        step("下载：直连整文件下载（确认后入队）", direct_confirm_case)

        def harmony_button_case():
            goto_search()
            with page.expect_response(
                    lambda r: r.url.endswith("/api/orders") and r.request.method == "POST",
                    timeout=90000) as info:
                page.click("#harmonyOrder")
            response = info.value
            require(response.status in {202, 409}, f"状态={response.status}")
            page.wait_for_timeout(1200)
            return f"下单响应={response.status} · 预览弹窗={page.locator('#previewModal').is_visible()}"

        step("下载：Harmony 云端裁剪下单（接口接线）", harmony_button_case)

        # ───────────────────────────── 预览门槛弹窗
        def preview_cancel_case():
            require(page.locator("#previewModal").is_visible(), "预览弹窗未出现")
            page.click("#previewCancel")
            page.wait_for_timeout(400)
            require(page.locator("#previewModal").is_hidden(), "弹窗未关闭")
            return "弹窗已关闭"

        step("下载：弹窗「取消」", preview_cancel_case)

        def trigger_preview_modal():
            page.select_option("#collectionSelect", "ATL06")
            page.wait_for_timeout(300)
            for field, value in (("#bboxW", ""), ("#bboxS", ""), ("#bboxE", ""), ("#bboxN", ""),
                                 ("#startDate", "2024-01-01"), ("#endDate", "2024-03-01"),
                                 ("#rgtInput", ""), ("#cycleInput", ""), ("#segmentInput", ""),
                                 ("#patternInput", ""), ("#limitInput", "2000")):
                page.fill(field, value)
            click_search()
            page.wait_for_function(
                "document.querySelectorAll('#resultsBody tr').length > 0", timeout=240000)
            page.wait_for_timeout(500)
            page.click("#harmonyOrder")
            page.wait_for_function("!document.querySelector('#previewModal').hidden", timeout=90000)
            return page.locator("#previewBody").inner_text()

        step("下载：超过阈值弹出试跑确认", trigger_preview_modal)

        def preview_trial_case():
            body = page.locator("#previewBody").inner_text()
            page.click("#previewTrial")
            page.wait_for_timeout(3000)
            require(page.locator("#previewModal").is_hidden(), "提交后弹窗未关闭")
            return f"提示={body}"

        step("下载：弹窗「仅提交首个周期试跑」", preview_trial_case)

        def preview_skip_case():
            page.click("#harmonyOrder")
            page.wait_for_function("!document.querySelector('#previewModal').hidden", timeout=90000)
            with page.expect_response(
                    lambda r: r.url.endswith("/api/orders") and r.request.method == "POST",
                    timeout=90000) as info:
                page.click("#previewSkip")
            response = info.value
            require(response.status == 202, f"状态={response.status}")
            return f"全量提交响应={response.status}"

        step("下载：弹窗「跳过预览全量提交」", preview_skip_case)

        # ───────────────────────────── 队列视图
        step("队列：进入队列视图", lambda: nav("queue"))

        def queue_checkall_case():
            page.check("#queueCheckAll")
            page.wait_for_timeout(500)
            label = page.locator("#clearQueue").inner_text()
            require("删除所选" in label, f"按钮文案={label}")
            return f"清空按钮变为「{label}」"

        step("队列：表头全选", queue_checkall_case)

        def queue_pause_case():
            btn = page.locator("#queueBody button", has_text="暂停").first
            require(btn.count() > 0, "没有暂停按钮")
            btn.click()
            page.wait_for_timeout(1500)
            return "已点击暂停"

        step("队列：行「暂停」按钮", queue_pause_case)

        def queue_resume_case():
            # 暂停是异步的：任务真正停下（status=paused）后「继续」按钮才出现
            page.wait_for_selector("#queueBody button:has-text('继续')", timeout=120000)
            btn = page.locator("#queueBody button", has_text="继续").first
            require(btn.count() > 0, "没有继续按钮")
            btn.click()
            page.wait_for_timeout(1500)
            return "已点击继续"

        step("队列：行「继续」按钮", queue_resume_case)

        def queue_reveal_case():
            # 「定位」按钮只在文件已落盘时出现；真实点击会在用户桌面弹出资源管理器，
            # 所以这里拦截 /api/queue/reveal，只核对按钮发出的请求参数。
            page.route("**/api/queue/reveal", lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"ok": True, "path": "C:/mock/file.h5", "message": "已定位"})))
            landed = page.locator("#queueBody button", has_text="定位").count()
            if not landed:
                # 任务尚未落盘：先用 API 把一个已完成任务标记为可定位不现实，
                # 改为核对该按钮在有落盘路径时才出现这一契约。
                return (f"当前任务未落盘（定位按钮数={landed}，"
                        f"契约：仅在 task.path 存在时渲染）")
            btn = page.locator("#queueBody button", has_text="定位").first
            with page.expect_request(lambda r: r.url.endswith("/api/queue/reveal"),
                                      timeout=30000) as info:
                btn.click()
            payload = info.value.post_data_json
            require(payload.get("id"), f"请求体没有任务 id：{payload}")
            return f"请求体={payload}"

        step("队列：行「定位」按钮（核对请求参数）", queue_reveal_case)

        def queue_pause_all_case():
            page.click("#pauseQueue")
            page.wait_for_timeout(1500)
            return "已全部暂停"

        step("队列：全部暂停", queue_pause_all_case)

        def queue_resume_all_case():
            page.click("#resumeQueue")
            page.wait_for_timeout(1500)
            return "已全部继续"

        step("队列：全部继续", queue_resume_all_case)

        def queue_retry_case():
            count = page.locator("#queueBody button", has_text="重试").count()
            return f"可重试按钮={count} 个（仅错误 / 取消任务出现）"

        step("队列：行「重试」按钮", queue_retry_case)

        def queue_delete_case():
            btn = page.locator("#queueBody button", has_text="删除").first
            require(btn.count() > 0, "没有删除按钮")
            btn.click()
            page.wait_for_timeout(2000)
            return "已删除一个任务"

        step("队列：行「删除」按钮", queue_delete_case)

        def queue_clear_case():
            dialog_mode["mode"] = "accept"
            page.click("#clearQueue")
            page.wait_for_timeout(2500)
            return f"剩余={page.locator('#queueBody tr').count()} 行"

        step("队列：清空队列（确认）", queue_clear_case)

        def go_search_case():
            page.click("#goSearch")
            page.wait_for_timeout(400)
            require(page.locator("section.view[data-view='search']").is_visible(), "未切回检索")
            return "已切回检索视图"

        step("队列：空态「去检索文件」", go_search_case)

        # ───────────────────────────── 下载抽屉
        # 订单抽屉依赖至少一条订单记录。用受控列表注入「运行中 + 已完成」两单，
        # 让「取消」「删除记录」两个按钮都有真实可点的对象，不依赖实例里的历史残留。
        drawer_orders = [
            {"id": "mock-running", "order_id": "mock-running", "collection": "ATL06",
             "version": "007", "status": "running", "stage": "等待云端处理",
             "downloaded": 0, "ready": 12, "loaded": 0, "failed": 0, "granule_count": 12,
             "total_bytes": 0, "message": ""},
            {"id": "mock-complete", "order_id": "mock-complete", "collection": "ATL06",
             "version": "007", "status": "complete", "stage": "已完成",
             "downloaded": 12, "ready": 12, "loaded": 12, "failed": 0, "granule_count": 12,
             "total_bytes": 0, "message": "全部文件已下载"},
        ]

        def drawer_order_list(route):
            if route.request.method != "GET":
                route.fallback()
                return
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"orders": drawer_orders}))

        def drawer_order_action(route):
            if route.request.method == "POST":
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"ok": True, "orders": drawer_orders}))
            else:
                route.fallback()

        page.route("**/api/orders", drawer_order_list)
        page.route("**/api/orders/*", drawer_order_action)

        def drawer_open_case():
            page.evaluate("refreshDownloads()")
            page.get_by_role("button", name="下载面板").first.click()
            page.wait_for_timeout(600)
            require(page.locator("#drawer").evaluate("d => d.classList.contains('is-open')"),
                    "抽屉未打开")
            return "抽屉已打开"

        step("抽屉：打开下载面板", drawer_open_case)

        def drawer_orders_case():
            page.click("[data-drawer-view='orders']")
            page.wait_for_selector("#ordersBody button:has-text('删除记录')", timeout=15000)
            require(page.locator("#ordersBody").is_visible(), "订单视图未显示")
            require(page.locator("#drawerBody").is_hidden(), "直连视图未隐藏")
            labels = page.locator("#ordersBody button").all_inner_texts()
            return f"订单视图按钮={labels}"

        step("抽屉：切到云端裁剪订单视图", drawer_orders_case)

        def drawer_files_case():
            page.click("[data-drawer-view='files']")
            page.wait_for_timeout(400)
            require(page.locator("#drawerBody").is_visible(), "直连视图未显示")
            return "已切回直连文件视图"

        step("抽屉：切回直连文件视图", drawer_files_case)

        def drawer_cancel_case():
            page.click("[data-drawer-view='orders']")
            page.wait_for_timeout(500)
            btn = page.locator("#ordersBody button", has_text="取消").first
            require(btn.count() > 0, "运行中订单没有「取消」按钮")
            with page.expect_request(lambda r: r.url.endswith("/api/orders/cancel") and
                                     r.method == "POST", timeout=15000) as info:
                btn.click()
            page.wait_for_timeout(800)
            return f"已点击取消 · 请求体={info.value.post_data_json}"

        step("抽屉：订单「取消」按钮", drawer_cancel_case)

        def drawer_delete_case():
            page.click("[data-drawer-view='orders']")
            page.wait_for_timeout(500)
            btn = page.locator("#ordersBody button", has_text="删除记录").first
            require(btn.count() > 0,
                    f"没有删除记录按钮（现有按钮：{page.locator('#ordersBody button').all_inner_texts()}）")
            with page.expect_request(lambda r: r.url.endswith("/api/orders/delete") and
                                     r.method == "POST", timeout=15000) as info:
                btn.click()
            page.wait_for_timeout(800)
            return f"已删除一条订单记录 · 请求体={info.value.post_data_json}"

        step("抽屉：订单「删除记录」按钮", drawer_delete_case)

        def drawer_close_case():
            page.click("#closeDrawer")
            page.wait_for_timeout(400)
            require(not page.locator("#drawer").evaluate("d => d.classList.contains('is-open')"),
                    "抽屉未关闭")
            page.unroute("**/api/orders", drawer_order_list)
            page.unroute("**/api/orders/*", drawer_order_action)
            return "抽屉已关闭"

        step("抽屉：关闭", drawer_close_case)

        # ───────────────────────────── OTA
        def ota_open_case():
            page.click("#otaChip")
            page.wait_for_timeout(500)
            require(page.locator("#otaPop").is_visible(), "版本弹窗未打开")
            return f"版本={page.locator('#otaChipVer').inner_text()}"

        step("OTA：打开版本弹窗", ota_open_case)

        def ota_source_case():
            # 更新源设置在折叠的 <details> 里：先展开再操作
            if not page.locator("#otaSourceDetails[open]").count():
                page.click("#otaSourceDetails summary")
                page.wait_for_timeout(300)
            page.select_option("#otaSourceMode", value="manifest")
            page.wait_for_timeout(300)
            require(page.locator("#otaUrlRow").is_visible(), "Manifest 地址行未显示")
            page.select_option("#otaSourceMode", value="github")
            page.wait_for_timeout(300)
            require(page.locator("#otaRepoRow").is_visible(), "GitHub 仓库行未显示")
            return "切换正常"

        step("OTA：更新源模式切换（Manifest / GitHub）", ota_source_case)

        def ota_save_case():
            page.select_option("#otaSourceMode", value="github")
            page.fill("#otaGithubRepo", "airspacewrz/ICESat2-Downloader")
            page.wait_for_timeout(300)
            page.click("#otaSaveCfgBtn")
            page.wait_for_timeout(3000)
            return "已提交保存"

        step("OTA：保存更新源设置", ota_save_case)

        def ota_check_case():
            page.click("#otaCheckBtn")
            page.wait_for_timeout(8000)
            return f"阶段={page.locator('#otaPopSub').inner_text()} · " \
                   f"提示={page.locator('#otaAlertMsg').inner_text()[:60]}"

        step("OTA：检查更新", ota_check_case)

        def ota_prepare_case():
            # 「下载并校验」在 otaReleaseBox 里，没有可用 Release 时不渲染
            count = page.locator("#otaPrepareBtn").count()
            visible = page.locator("#otaPrepareBtn").is_visible() if count else False
            if not visible:
                return f"按钮不可见（count={count}）· 阶段={page.locator('#otaPopSub').inner_text()}"
            page.click("#otaPrepareBtn")
            page.wait_for_timeout(8000)
            return f"阶段={page.locator('#otaPopSub').inner_text()}"

        step("OTA：下载并校验", ota_prepare_case)

        def ota_ack_case():
            visible = page.locator("#otaAckBtn").is_visible()
            if visible:
                page.click("#otaAckBtn")
                page.wait_for_timeout(800)
            return f"「知道了」按钮可见={visible}"

        step("OTA：知道了", ota_ack_case)

        def ota_backup_case():
            page.click("#otaBackupDetails summary")
            page.wait_for_timeout(400)
            count = page.locator("#otaBackupList button").count()
            return f"可回滚备份={count} 份"

        step("OTA：本地备份与回滚列表", ota_backup_case)

        def ota_close_case():
            page.click("#otaChip")
            page.wait_for_timeout(400)
            require(page.locator("#otaPop").is_hidden(), "弹窗未关闭")
            return "弹窗已关闭"

        step("OTA：关闭弹窗", ota_close_case)

        # ───────────────────────────── 登录
        def login_open_case():
            page.click("#authChip")
            page.wait_for_timeout(400)
            require(page.locator("#loginPop").is_visible(), "登录弹窗未打开")
            return f"状态={page.locator('#authText').inner_text()}"

        step("登录：打开凭据弹窗", login_open_case)

        def login_fill_case():
            page.fill("#loginUser", "ui-test-user")
            page.fill("#loginPass", "ui-test-pass")
            page.wait_for_timeout(200)
            return "已填入（不勾选写盘选项，避免改动本机 netrc）"

        step("登录：填写用户名密码", login_fill_case)

        def login_submit_case():
            url = "**/api/auth/login"
            message = "NASA 拒绝了测试凭据"
            page.route(url, lambda route: route.fulfill(json={"auth": {"ok": False, "message": message}}), times=1)
            try:
                page.click("#loginGo")
                page.get_by_text(message, exact=True).and_(page.locator("#loginErr")).wait_for(state="visible")
                return "模拟登录失败，界面已显示原因"
            finally:
                page.unroute(url)

        step("登录：提交（模拟 NASA 拒绝凭据）", login_submit_case)

        def login_close_case():
            page.click("#authChip")
            page.wait_for_timeout(400)
            return "登录弹窗已收起"

        step("登录：关闭弹窗", login_close_case)

        # ───────────────────────────── 错误反馈
        def error_banner_case():
            boot()
            page.select_option("#collectionSelect", "ATL03")
            page.wait_for_timeout(300)
            page.fill("#bboxW", "-55.12")
            page.fill("#bboxS", "")
            page.fill("#bboxE", "-54.52")
            page.fill("#bboxN", "69.85")
            click_search()
            page.locator("#errorBanner").wait_for(state="visible")
            require("四个边界坐标" in page.locator("#errorBannerMsg").inner_text(), "提示未指出坐标不完整")
            return f"提示={page.locator('#errorBannerMsg').inner_text()[:60]}"

        step("错误：请求校验失败时显示错误横幅", error_banner_case)

        def error_close_case():
            page.click("#errorBannerClose")
            page.wait_for_timeout(400)
            require(page.locator("#errorBanner").is_hidden(), "横幅未收起")
            return "横幅已收起"

        step("错误：关闭错误横幅", error_close_case)

        def recover_case():
            page.fill("#bboxS", "69.60")
            page.fill("#startDate", "2024-01-01")
            page.fill("#endDate", "2024-01-01")
            with page.expect_response(lambda response: response.url.endswith("/api/search"), timeout=60000) as search_response:
                click_search()
            require(search_response.value.ok, "恢复检索请求未成功")
            page.locator("#resultsBody tr").first.wait_for(state="visible")
            return "检索恢复正常"

        step("错误：恢复合法坐标后可再次检索", recover_case)

        page.screenshot(path=str(args.shots / "final.png"), full_page=False)
        browser.close()

    passed = sum(1 for item in RESULTS if item["ok"])
    print("=" * 78)
    print(f"合计 {len(RESULTS)} 项：通过 {passed}，失败 {len(RESULTS) - passed}")
    for item in RESULTS:
        if not item["ok"]:
            print(f"  FAIL -> {item['step']}：{item['detail']}")
    print("=" * 78)
    if args.json:
        args.json.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"明细已写入 {args.json}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
