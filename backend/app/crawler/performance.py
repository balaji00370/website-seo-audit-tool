"""Browser-side performance measurement.

LCP and CLS come from PerformanceObserver. TBT (Total Blocking Time) is the
lab stand-in for INP: the part of every long task beyond 50 ms, summed.
These are simplified lab measurements: CLS is a plain sum of layout shifts
(no session windows) and TBT counts all long tasks seen before measurement.
"""

from dataclasses import dataclass

VITALS_INIT_SCRIPT = """
window.__seoVitals = { lcp: null, cls: 0, tbt: 0 };
try {
  new PerformanceObserver((list) => {
    const entries = list.getEntries();
    const last = entries[entries.length - 1];
    if (last) window.__seoVitals.lcp = last.startTime;
  }).observe({ type: 'largest-contentful-paint', buffered: true });
} catch (e) {}
try {
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) if (!e.hadRecentInput) window.__seoVitals.cls += e.value;
  }).observe({ type: 'layout-shift', buffered: true });
} catch (e) {}
try {
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) window.__seoVitals.tbt += Math.max(0, e.duration - 50);
  }).observe({ type: 'longtask', buffered: true });
} catch (e) {}
"""

COLLECT_SCRIPT = """
() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const resources = performance.getEntriesByType('resource');
  let bytes = nav ? (nav.transferSize || nav.encodedBodySize || 0) : 0;
  for (const r of resources) bytes += r.transferSize || r.encodedBodySize || 0;
  const v = window.__seoVitals || {};
  return {
    ttfb: nav ? nav.responseStart - nav.startTime : null,
    load: nav && nav.loadEventEnd > 0 ? nav.loadEventEnd - nav.startTime : performance.now(),
    bytes: bytes,
    requests: resources.length + 1,
    lcp: v.lcp,
    cls: v.cls,
    tbt: v.tbt,
  };
}
"""


@dataclass
class PerformanceData:
    ttfb_ms: int | None = None
    load_ms: int | None = None
    lcp_ms: int | None = None
    cls: float | None = None
    tbt_ms: int | None = None
    page_bytes: int | None = None
    request_count: int | None = None


def _int(value) -> int | None:
    return None if value is None else int(round(value))


def parse_performance(raw: dict, header_bytes: int) -> PerformanceData:
    return PerformanceData(
        ttfb_ms=_int(raw.get("ttfb")),
        load_ms=_int(raw.get("load")),
        lcp_ms=_int(raw.get("lcp")),
        cls=round(raw["cls"], 4) if raw.get("cls") is not None else None,
        tbt_ms=_int(raw.get("tbt")),
        # Cross-origin resources often report a size of 0 to JavaScript, so we
        # also add up Content-Length headers and keep the larger total.
        page_bytes=max(int(raw.get("bytes") or 0), header_bytes),
        request_count=_int(raw.get("requests")),
    )
