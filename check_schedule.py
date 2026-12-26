"""用本地两份页面核对餐饮和浴室时段，需要 Playwright 与 Chromium。"""

from pathlib import Path
import re
import sys

from playwright.sync_api import sync_playwright


HERE = Path(__file__).resolve().parent
DEFAULT_LOOKUP = HERE.parent / "cau-logistics-lookup"


def minutes(text):
    h, m = map(int, text.split(":"))
    return h * 60 + m


def check(browser, lookup_dir):
    guide = browser.new_page(timezone_id="America/New_York")
    lookup = browser.new_page(timezone_id="America/New_York")
    for page, folder in [(guide, HERE), (lookup, lookup_dir)]:
        page.route("https://**/*", lambda route: route.abort())
        page.goto((folder / "index.html").resolve().as_uri())

    rows = guide.locator("tr[data-segs]").evaluate_all("""rows => rows.map(row => {
      const label = row.cells[0];
      const name = label.firstChild.textContent;
      const place = row.cells[1].textContent;
      const detail = label.querySelector('small:not(.mobile-phone)')?.textContent || '';
      const campus = row.closest('table').caption.textContent.startsWith('西') ||
                     name.startsWith('西区') ? 'west' : 'east';
      return [campus, name.replace(/^[东西]区/, '') + (place==='—' ? detail.split(' · ')[0] : place),
              row.querySelector('a[href^="tel:"]').href.slice(-8), row.dataset.segs];
    })""")
    actual = lookup.locator("#g-food .row,#g-bath .row").evaluate_all("""rows => rows.map(row =>
      [row.dataset.campus, row.querySelector('.nm').textContent, row.querySelector('.tel').textContent,
       row.querySelector('.hrs').textContent])""")
    keys = [(campus, label) for campus, label, *_ in rows]
    mapping = {(campus, label): (phone, text) for campus, label, phone, text in actual}
    assert len(set(keys)) == len(rows) == len(mapping) == len(actual) == 19
    assert set(keys) == set(mapping), set(keys) ^ set(mapping)

    points = set()
    for campus, label, phone, raw in rows:
        number, hours = mapping[campus, label]
        assert number == phone, (campus, label, number, phone)
        times = re.findall(r"\d+:\d+", raw)
        assert times == re.findall(r"\d+:\d+", hours), (campus, label, raw, hours)
        for t in times:
            points.update(minutes(t) + offset for offset in (-1, 0, 1))

    for minute in sorted(points):
        guide.evaluate("""minute => {
          const value = Date.UTC(2026, 11, 25, -8, minute);
          window.RealDate ||= Date;
          window.Date = class extends RealDate { constructor(...args){ super(...(args.length ? args : [value])); } };
          document.dispatchEvent(new Event('visibilitychange'));
        }""", minute)
        lookup.evaluate("""m => {
          const input = document.getElementById('tInput');
          input.value = new Date(m*60000).toISOString().slice(11,16);
          input.dispatchEvent(new Event('change'));
        }""", minute)
        states = guide.locator("tr[data-segs] .st").all_text_contents()
        other = lookup.locator("#g-food .st,#g-bath .st").all_text_contents()
        compare = dict(zip(mapping, other, strict=True))
        for key, state in zip(keys, states, strict=True):
            left = state if state.startswith("开放") else "关闭"
            right = compare[key] if compare[key].startswith("开放") else "关闭"
            assert left == right, (key, minute, left, right)
    print(f"通过 {len(keys)} 个地点、{len(points)} 个边界时刻的比较")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            check(browser, Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LOOKUP)
        finally:
            browser.close()
