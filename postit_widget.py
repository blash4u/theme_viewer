# ==================================
# postit_widget.py (무캐시 자동 새로고침 · 날짜/시간 표기 · 380px 세로 자동 리사이징 완성본)
# ==================================
import os
import html
import traceback

def generate_postit_html(
    output_path,
    category_data,
    supply_data,
    index_data,
    leader_stocks,
    news_data,
    current_dt_str,
    is_market_closed=False,
    next_open_time=None
):
    try:
        # 1. 지수 미니 배지 생성
        def _idx_badge(name, d):
            val = d.get('value', 'N/A')
            rate = d.get('rate', '0.00%')
            cls = "flat"
            if str(rate).startswith('+') and rate != "+0.00%":
                cls = "up"
            elif str(rate).startswith('-'):
                cls = "down"
            return f"""
            <div class="idx-card {cls}">
                <div class="idx-top">{name}</div>
                <div class="idx-num">{val} <span class="idx-rt">({rate})</span></div>
            </div>"""

        kospi_badge = _idx_badge("KOSPI", (index_data or {}).get("KOSPI", {}))
        kosdaq_badge = _idx_badge("KOSDAQ", (index_data or {}).get("KOSDAQ", {}))

        # 2. 강세 테마 TOP 4 추출
        exclude_cats = {"삼전+닉스", "KOSPI 100 - TOP 5", "KOSDAQ 50 - TOP 5"}
        theme_list = []
        for cat_name, d in (category_data or {}).items():
            if cat_name in exclude_cats or not d:
                continue
            val = d.get('total_value_억', 0)
            if val <= 0:
                continue
            sup = (supply_data or {}).get(cat_name, {'inst': 0, 'foreign': 0})
            inst_uk = round(sup.get('inst', 0) / 100)
            for_uk = round(sup.get('foreign', 0) / 100)
            top_stocks = d.get('top_10_info', [])[:3]
            theme_list.append({
                "name": cat_name,
                "value": val,
                "inst": inst_uk,
                "foreign": for_uk,
                "stocks": top_stocks
            })

        theme_list.sort(key=lambda x: x['value'], reverse=True)
        top_themes = theme_list[:4]

        themes_html = ""
        if top_themes:
            for idx, t in enumerate(top_themes, 1):
                stk_tags = [f"<span class='stk-chip'>{s['name']} <b>{s['value_억']:,}억</b></span>" for s in t['stocks']]
                stk_line = " ".join(stk_tags) if stk_tags else "<span class='muted'>100억 이상 종목 없음</span>"

                inst_cls = "pos" if t['inst'] > 0 else ("neg" if t['inst'] < 0 else "")
                for_cls = "pos" if t['foreign'] > 0 else ("neg" if t['foreign'] < 0 else "")

                themes_html += f"""
                <div class="theme-item">
                    <div class="theme-top">
                        <span class="theme-title">{idx}. {t['name']}</span>
                        <span class="theme-val">{t['value']:,}억</span>
                    </div>
                    <div class="theme-sup">
                        기관 <span class="{inst_cls}">{t['inst']:+,}억</span> · 외인 <span class="{for_cls}">{t['foreign']:+,}억</span>
                    </div>
                    <div class="theme-stocks">{stk_line}</div>
                </div>
                """
        else:
            themes_html = "<div class='empty-msg'>집계된 강세 테마 데이터가 없습니다.</div>"

        # 3. 실시간 주도주 TOP 5
        leaders_html = ""
        if leader_stocks:
            for s in leader_stocks[:5]:
                reasons = "/".join(s.get('reasons', [])[:3])
                leaders_html += f"""
                <li>
                    <span class="ld-name">{s['name']}</span>
                    <span class="ld-meta"><b>{s['score']}점</b> ({reasons})</span>
                </li>
                """
        else:
            leaders_html = "<li class='muted'>주도주 데이터 대기 중</li>"

        # 4. 실시간 특징주 뉴스 4줄
        news_html = ""
        if news_data:
            for n in news_data[:4]:
                title = html.escape(n.get('title', ''))
                link = html.escape(n.get('link', '#'), quote=True)
                news_html += (
                    f"<li>"
                    f"<a href='{link}' target='_blank' rel='noopener noreferrer' title='{title}'>"
                    f"🔗 {title}</a>"
                    f"</li>"
                )
        else:
            news_html = "<li class='muted'>수신된 속보 없음</li>"

        # 날짜(MM-DD) + 시간(HH:MM) 동시 표기로 과거 캐시 즉시 식별
        date_time_str = current_dt_str[5:] if len(current_dt_str) >= 16 else current_dt_str
        status_label = f"{date_time_str} (장마감)" if is_market_closed else date_time_str
        refresh_sec = 300 if is_market_closed else 50

        full_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
<meta http-equiv="Pragma" content="no-cache" />
<meta http-equiv="Expires" content="0" />
<title>📌 실시간 테마 포스트잇</title>
<style>
    * {{ box-sizing: border-box; }}
    html, body {{
        margin: 0;
        padding: 0;
        width: 100%;
        font-family: 'Malgun Gothic', -apple-system, BlinkMacSystemFont, sans-serif;
        background-color: #fef9c3;
        color: #1f2937;
        font-size: 12px;
        line-height: 1.35;
        overflow-x: hidden;
    }}
    .postit-wrap {{
        width: 100%;
        padding: 8px 10px 12px;
        background: linear-gradient(180deg, #fef08a 0%, #fef9c3 12%, #fefce8 100%);
        border-top: 4px solid #eab308;
    }}
    .header {{
        display: flex; justify-content: space-between; align-items: center;
        border-bottom: 1px dashed #ca8a04;
        padding-bottom: 5px; margin-bottom: 7px;
    }}
    .header-title {{ font-weight: 800; font-size: 13.5px; color: #854d0e; }}
    .header-right {{ display: flex; align-items: center; gap: 4px; }}
    .header-time {{ font-size: 10.5px; color: #713f12; background: rgba(255,255,255,0.78); padding: 2px 6px; border-radius: 4px; font-weight: 700; }}
    .popup-btn {{
        background: #ca8a04; color: #fff; border: none; border-radius: 4px;
        padding: 2px 6px; font-size: 10.5px; font-weight: bold; cursor: pointer;
    }}
    .popup-btn:hover {{ background: #a16207; }}

    .idx-row {{ display: flex; gap: 6px; margin-bottom: 8px; }}
    .idx-card {{
        flex: 1; text-align: center; padding: 4px 4px; border-radius: 6px;
        background: rgba(255,255,255,0.88); border: 1px solid rgba(0,0,0,0.06);
    }}
    .idx-top {{ font-size: 10px; font-weight: 700; color: #6b7280; }}
    .idx-num {{ font-size: 11.5px; font-weight: 800; margin-top: 1px; }}
    .idx-rt {{ font-size: 10.5px; }}
    .idx-card.up .idx-num {{ color: #dc2626; }}
    .idx-card.down .idx-num {{ color: #2563eb; }}
    .idx-card.flat .idx-num {{ color: #374151; }}

    .sec-title {{
        font-size: 11.5px; font-weight: 800; color: #713f12;
        margin: 8px 0 4px; display: flex; align-items: center; justify-content: space-between;
    }}
    .theme-item {{
        background: rgba(255, 255, 255, 0.9);
        border-left: 3px solid #f59e0b;
        border-radius: 5px;
        padding: 5px 8px;
        margin-bottom: 5px;
        box-shadow: 0 1px 2px rgba(0,0,0,0.04);
    }}
    .theme-top {{ display: flex; justify-content: space-between; align-items: center; }}
    .theme-title {{ font-weight: 800; font-size: 12.5px; color: #111827; }}
    .theme-val {{ font-weight: 700; font-size: 11.5px; color: #b45309; }}
    .theme-sup {{ font-size: 10.5px; color: #4b5563; margin: 1px 0 3px; }}
    .pos {{ color: #dc2626; font-weight: 700; }}
    .neg {{ color: #2563eb; font-weight: 700; }}
    .theme-stocks {{ display: flex; flex-wrap: nowrap; gap: 3px; overflow: hidden; }}
    .stk-chip {{
        background: #fef3c7; color: #78350f;
        padding: 1px 5px; border-radius: 3px; font-size: 10.5px;
        white-space: nowrap;
    }}
    .box-list {{
        list-style: none; margin: 0; padding: 5px 8px;
        background: rgba(255, 255, 255, 0.88);
        border-radius: 5px;
    }}
    .box-list li {{
        display: flex; justify-content: space-between; align-items: center;
        padding: 2.5px 0; border-bottom: 1px dotted #e5e7eb; font-size: 11.5px;
    }}
    .box-list li:last-child {{ border-bottom: none; }}
    .ld-name {{ font-weight: 700; color: #1f2937; }}
    .ld-meta {{ font-size: 10.5px; color: #4b5563; }}
    .ld-meta b {{ color: #dc2626; }}

    .news-list {{
        list-style: none; margin: 0; padding: 5px 8px;
        background: rgba(255, 255, 255, 0.9);
        border-radius: 5px;
    }}
    .news-list li {{
        padding: 3px 0;
        border-bottom: 1px dotted #e5e7eb;
        font-size: 11px;
        line-height: 1.3;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}
    .news-list li:last-child {{ border-bottom: none; }}
    .news-list a {{
        text-decoration: none; color: #1e3a8a; font-weight: 500;
    }}
    .news-list a:hover {{ text-decoration: underline; color: #dc2626; }}
    .muted {{ color: #9ca3af; font-size: 10.5px; }}
    .empty-msg {{ color: #6b7280; font-size: 11.5px; padding: 6px; text-align: center; background: rgba(255,255,255,0.6); border-radius: 5px; }}
</style>
</head>
<body>
<div class="postit-wrap" id="postit-root">
    <div class="header">
        <span class="header-title">📌 실시간 테마 포스트잇</span>
        <div class="header-right">
            <span class="header-time">{status_label}</span>
            <button class="popup-btn" id="popupBtn" onclick="openMiniPopup()" title="380px 세로 자동 리사이징 팝업창으로 열기">미니창</button>
        </div>
    </div>

    <div class="idx-row">
        {kospi_badge}
        {kosdaq_badge}
    </div>

    <div class="sec-title">🔥 수급 강세 테마 TOP 4</div>
    {themes_html}

    <div class="sec-title">🏆 실시간 주도주 스코어 TOP 5</div>
    <ul class="box-list">
        {leaders_html}
    </ul>

    <div class="sec-title">📰 특징주 속보 <span style="font-size:10px;font-weight:normal;color:#92400e;">(클릭 시 이동)</span></div>
    <ul class="news-list">
        {news_html}
    </ul>
</div>

<script>
    function autoResizeHeight() {{
        try {{
            const wrap = document.getElementById('postit-root');
            if (!wrap) return;
            const chromeH = window.outerHeight - window.innerHeight;
            const frameH = (chromeH > 0 && chromeH < 120) ? chromeH : 36;
            const contentH = wrap.offsetHeight;
            const maxH = window.screen.availHeight - 30;
            const targetH = Math.min(maxH, Math.max(240, contentH + frameH + 6));
            window.resizeTo(380, targetH);
        }} catch (e) {{}}
    }}

    if (window.opener) {{
        const btn = document.getElementById('popupBtn');
        if (btn) btn.style.display = 'none';
    }}

    window.addEventListener('load', function() {{
        setTimeout(autoResizeHeight, 80);
        setTimeout(autoResizeHeight, 300);
    }});

    // 브라우저 캐시를 무시하고 항상 최신 파일을 강제 로드하는 자동 새로고침
    setTimeout(function() {{
        const baseUrl = window.location.href.split('?')[0];
        window.location.replace(baseUrl + '?t=' + new Date().getTime());
    }}, {refresh_sec} * 1000);

    function openMiniPopup() {{
        const wrap = document.getElementById('postit-root');
        const initH = wrap ? Math.min(window.screen.availHeight - 30, wrap.offsetHeight + 42) : 680;
        const left = window.screen.availWidth - 400;
        const baseUrl = window.location.href.split('?')[0];
        window.open(
            baseUrl + '?t=' + new Date().getTime(),
            'BlashPostitPopup',
            'width=380,height=' + initH + ',left=' + left + ',top=20,menubar=no,toolbar=no,location=no,status=no,resizable=yes,scrollbars=no'
        );
    }}
</script>
</body>
</html>"""

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(full_html)
        print(f"✅ 포스트잇 위젯 HTML 저장 완료: {output_path}")
        return True

    except Exception as e:
        print(f"🚨 포스트잇 위젯 생성 오류: {e}")
        traceback.print_exc()
        return False