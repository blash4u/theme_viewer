# === leader_report.py V7.1 ===
# "주도주 리포트" 생성 모듈
# --------------------------
# [목적]
# 1. 거래대금, 조회순위, 거래량, 외인/기관/프로그램 순매수 상위 API 호출
# 2. 상위 랭킹에 중복으로 등장하는 '주도주' 스코어링
# 3. 주도주가 속한 '주도 테마' 집계 (포함된 종목명도 함께 집계)
# 4. 이 모든 것을 HTML 팝업(Modal)으로 생성하여 반환

import os
import requests
import traceback
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

# config.py에서 host_url 가져오기 (API 호출 시 필요)
try:
    from config import host_url
except ImportError:
    host_url = "https://api.kiwoom.com" # Fallback
host_url = os.environ.get("HOST_URL") or host_url

# main.py의 ETF 필터 키워드 (유지보수 일관성을 위해 동일하게 사용)
FILTER_KEYWORDS = [
    "스팩", "ETN", "KODEX", "TIGER", "ARIRANG", "HANARO", "KOSEF", 
    "SOL", "RISE", "PLUS", " K ", "ACE","KIWOOM"
    "액티브", "TIMEFOLIO", "KoAct"
]

def _clean_code(raw_code):
    """ 종목코드에서 숫자 6자리만 추출합니다. """
    if not raw_code:
        return None
    cleaned = re.sub(r'\D', '', raw_code)
    if len(cleaned) >= 6:
        return cleaned[:6]
    return None

def _is_filtered(stock_name):
    """ ETF, 스팩, 우선주 등을 필터링합니다. """
    # 1. 우선주 필터
    if stock_name.endswith("우") or stock_name.endswith(" C"):
        return True
    
    # 2. ETF/ETN/상품 필터
    name_with_spaces = f" {stock_name} "
    if any(keyword in name_with_spaces for keyword in FILTER_KEYWORDS):
        return True
    return False

# ---------------------------------
# [HELPER 1] API 응답 파서
# ---------------------------------
def _parse_api_response(api_id, json_data, list_key, code_key, name_key):
    """
    API 응답(JSON)을 받아 [ (종목코드, 종목명) ] set을 반환합니다.
    ETF, 스팩, 우선주 등은 필터링합니다.
    (V7.1: 데이터 없음/조회결과 없음 오류는 터미널에 출력하지 않음)
    """
    result_set = set()
    try:
        rt_cd = str(json_data.get('rt_cd', json_data.get('return_code', '')))
        
        if rt_cd != '0':
            msg = json_data.get('msg1', json_data.get('return_msg', 'N/A'))
            # ⭐ [수정] 데이터 없음/조회 결과 없음 (FCNT0001) 오류는 출력하지 않음
            if "데이터가 없습니다" not in msg and "조회결과가 없습니다" not in msg and "FCNT0001" not in msg:
                    print(f"         - [Leader] {api_id} 응답 오류 (rt_cd:{rt_cd}) Msg: {msg}")
            return result_set

        stock_list = json_data.get(list_key, [])
        if not stock_list:
            # ⭐ [수정] 데이터 없음 로그 제거
            # print(f"         - [Leader] {api_id} 데이터 없음 ('{list_key}' 키 확인)")
            return result_set

        for item in stock_list:
            stock_code = _clean_code(item.get(code_key))
            stock_name = item.get(name_key, "").strip()

            if not stock_code or not stock_name:
                continue

            if _is_filtered(stock_name):
                continue
                
            result_set.add((stock_code, stock_name))
            
    except Exception as e:
        print(f"🚨 [Leader] {api_id} 파싱 중 오류: {e}")
        # traceback.print_exc() # 상세 traceback은 주석 처리
        
    return result_set

# ---------------------------------
# [HELPER 2] 개별 API 호출 함수
# ---------------------------------

def fetch_transaction_amount_leaders(headers):
    """ (1) ka10032 - 거래대금 상위 (가중치 2) """
    local_headers = headers.copy()
    local_headers["api-id"] = "ka10032"
    url = f"{host_url}/api/dostk/rkinfo"
    params = { "mrkt_tp": "000", "mang_stk_incls": "0", "stex_tp": "3" } 
    
    try:
        res = requests.post(url, headers=local_headers, json=params, timeout=5)
        res.raise_for_status()
        return _parse_api_response("ka10032", res.json(), 
                                   "trde_prica_upper", "stk_cd", "stk_nm")
    except Exception as e:
        # print(f"🚨 [Leader] ka10032 (거래대금) API 호출 실패: {e}")
        return set()

def fetch_volume_leaders(headers):
    """ (2) ka10030 - 거래량 상위 (가중치 1) """
    local_headers = headers.copy()
    local_headers["api-id"] = "ka10030"
    url = f"{host_url}/api/dostk/rkinfo"
    params = {
        "mrkt_tp": "000", "sort_tp": "1", "mang_stk_incls": "0", 
        "crd_tp": "0", "trde_qty_tp": "0", "pric_tp": "0",
        "trde_prica_tp": "0", "mrkt_open_tp": "0", "stex_tp": "3"
    }
    
    try:
        res = requests.post(url, headers=local_headers, json=params, timeout=5)
        res.raise_for_status()
        return _parse_api_response("ka10030", res.json(), 
                                   "tdy_trde_qty_upper", "stk_cd", "stk_nm")
    except Exception as e:
        # print(f"🚨 [Leader] ka10030 (거래량) API 호출 실패: {e}")
        return set()

def fetch_search_rank_leaders(headers):
    """ (3) ka00198 - 실시간 조회 순위 (가중치 1) """
    local_headers = headers.copy()
    local_headers["api-id"] = "ka00198"
    url = f"{host_url}/api/dostk/stkinfo"
    params = { "qry_tp": "1" } # 1: 실시간 조회 순위
    
    try:
        res = requests.post(url, headers=local_headers, json=params, timeout=5)
        res.raise_for_status()
        return _parse_api_response("ka00198", res.json(), 
                                   "item_inq_rank", "stk_cd", "stk_nm")
    except Exception as e:
        # print(f"🚨 [Leader] ka00198 (조회순위) API 호출 실패: {e}")
        return set()

def fetch_investor_leaders(headers, orgn_tp):
    """ (4) ka10065 - 투자자별 순매수 상위 (외국인/기관) (가중치 1) """
    local_headers = headers.copy()
    local_headers["api-id"] = "ka10065"
    url = f"{host_url}/api/dostk/rkinfo"
    # orgn_tp: "9000" (외국인), "9999" (기관계)
    params = { "trde_tp": "1", "mrkt_tp": "000", "orgn_tp": orgn_tp }
    
    try:
        res = requests.post(url, headers=local_headers, json=params, timeout=5)
        res.raise_for_status()
        return _parse_api_response(f"ka10065({orgn_tp})", res.json(), 
                                   "opmr_invsr_trde_upper", "stk_cd", "stk_nm")
    except Exception as e:
        # print(f"🚨 [Leader] ka10065 (투자자: {orgn_tp}) API 호출 실패: {e}")
        return set()

def fetch_program_leaders(headers):
    """ (5) ka90003 - 프로그램 순매수 상위 (가중치 2) """
    local_headers = headers.copy()
    local_headers["api-id"] = "ka90003"
    url = f"{host_url}/api/dostk/stkinfo"
    # trde_upper_tp: "2" (순매수 상위)
    params = { "trde_upper_tp": "2", "amt_qty_tp": "1", "mrkt_tp": "P00101", "stex_tp": "3" }
    
    try:
        res = requests.post(url, headers=local_headers, json=params, timeout=5)
        res.raise_for_status()
        return _parse_api_response("ka90003", res.json(), 
                                   "prm_netprps_upper_50", "stk_cd", "stk_nm")
    except Exception as e:
        # print(f"🚨 [Leader] ka90003 (프로그램) API 호출 실패: {e}")
        return set()

# ---------------------------------
# [HELPER 3] HTML 팝업 생성기
# ---------------------------------
def _build_html_popup(leader_stocks, leader_themes):
    """
    집계된 주도주/주도테마 리스트를 받아 
    [팝업 버튼 + 팝업 Modal(숨겨진) + JS] HTML 코드를 생성합니다.
    """
    
    # ... (CSS, HTML, JS 코드는 V6.8/V7.0과 동일) ...

    # --- 주도주 HTML 리스트 생성 ---
    stock_html_list = []
    for stock in leader_stocks[:15]:
        name = stock.get('name', 'N/A')
        score = stock.get('score', 0)
        reasons_str = ", ".join(stock.get('reasons', []))
        stock_html_list.append(
            f"<li>{name} <span class='score'>({score}점)</span>"
            f"<span class='reasons'>[{reasons_str}]</span></li>"
        )
    if not stock_html_list:
        stock_html_list.append("<li>(스코어 3점 이상 주도주 없음)</li>")

    # --- 주도테마 HTML 리스트 생성 ---
    theme_html_list = []
    for theme_data in leader_themes[:10]:
        theme_name = theme_data.get("name", "N/A")
        count = theme_data.get("count", 0)
        stock_names = theme_data.get("stocks", []) 
        
        stocks_html = ""
        if stock_names:
            stocks_str = ", ".join(stock_names)
            stocks_html = f"<span class='reasons'>({stocks_str})</span>"
            
        theme_html_list.append(
            f"<li>{theme_name} <span class='score'>({count}회)</span>"
            f"{stocks_html}</li>"
        )
        
    if not theme_html_list:
        theme_html_list.append("<li>(주도주와 매칭된 테마 없음)</li>")


    # --- 팝업 버튼 + 팝업 HTML 구조 (CSS와 JS는 생략) ---
    css_styles = """
<style>
.leader-open-button {
    background-color: #007bff; color: white; border: none; padding: 8px 16px;
    font-size: 14px; font-weight: bold; border-radius: 5px; cursor: pointer; flex-shrink: 0;
}
.leader-open-button:hover { background-color: #0056b3; }
.leader-modal { display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; overflow: auto; background-color: rgba(0,0,0,0.6); padding-top: 60px; font-family: sans-serif, Arial, Helvetica; }
.leader-modal-content { background-color: #fefefe; margin: 5% auto; padding: 20px; border: 1px solid #888; width: 80%; max-width: 900px; border-radius: 10px; box-shadow: 0 5px 15px rgba(0,0,0,0.3); }
.leader-modal-close { color: #aaa; float: right; font-size: 28px; font-weight: bold; cursor: pointer; }
.leader-modal-close:hover, .leader-modal-close:focus { color: black; text-decoration: none; }
.leader-modal-header { padding-bottom: 10px; border-bottom: 1px solid #eee; font-size: 24px; color: #333; }
.leader-modal-body { display: flex; flex-direction: row; gap: 20px; margin-top: 15px; max-height: 60vh; overflow-y: auto; }
.leader-column { flex: 1; min-width: 0; }
.leader-column h3 { color: #0056b3; border-bottom: 2px solid #0056b3; padding-bottom: 5px; }
.leader-column ol { margin: 0; padding-left: 20px; font-size: 14px; line-height: 1.6; }
.leader-column li { margin-bottom: 5px; }
.leader-column .score { font-weight: bold; color: #d94545; margin-left: 5px; }
.leader-column .reasons { font-size: 0.85em; color: #777; display: block; margin-left: 5px; }
</style>
"""

    popup_html = f"""
<button id="openLeaderModal" class="leader-open-button">🏆 실시간 주도주 리포트 열기</button>

<div id="leaderReportModal" class="leader-modal">
    <div class="leader-modal-content">
        <span class="leader-modal-close" id="closeLeaderModal">&times;</span>
        <div class="leader-modal-header">
            🏆 실시간 주도주 & 주도 테마 리포트
        </div>
        <div class="leader-modal-body">
            <div class="leader-column">
                <h3>주도주 (Score 3점 이상, Top 15)</h3>
                <ol>{''.join(stock_html_list)}</ol>
            </div>
            <div class="leader-column">
                <h3>주도 테마 (주도주 포함 수, Top 10)</h3>
                <ol>{''.join(theme_html_list)}</ol>
            </div>
        </div>
    </div>
</div>
"""

    js_script = """
<script>
document.addEventListener('DOMContentLoaded', function() {
    var modal = document.getElementById('leaderReportModal');
    var span = document.getElementById('closeLeaderModal');
    var btn = document.getElementById('openLeaderModal');

    if (btn) {
        btn.onclick = function() {
            if (modal) {
                modal.style.display = 'block';
            }
        }
    }

    if (span) {
        span.onclick = function() {
            modal.style.display = 'none';
        }
    }

    window.onclick = function(event) {
        if (event.target == modal) {
            modal.style.display = 'none';
        }
    }
});
</script>
"""
    
    return f"{css_styles}{popup_html}{js_script}"

# ---------------------------------
# [MAIN] 외부 호출 함수
# ---------------------------------
def generate_leader_report_html(headers, stock_to_themes_lookup):
    """
    주도주/주도테마 리포트 팝업 HTML을 생성하여 반환합니다.
    """
    print("\n--- [Leader Report] 주도주 리포트 생성 시작 ---")
    
    # 1. 모든 API에서 리스트 호출 (병렬 처리)
    with ThreadPoolExecutor(max_workers=6) as executor:
        f_amount = executor.submit(fetch_transaction_amount_leaders, headers)
        f_search = executor.submit(fetch_search_rank_leaders, headers)
        f_foreign = executor.submit(fetch_investor_leaders, headers, "9000")
        f_institution = executor.submit(fetch_investor_leaders, headers, "9999")
        f_program = executor.submit(fetch_program_leaders, headers)
        f_volume = executor.submit(fetch_volume_leaders, headers)
        
        all_leaders = {
            "거래대금": f_amount.result(),
            "조회순위": f_search.result(),
            "외국인": f_foreign.result(),
            "기관": f_institution.result(),
            "프로그램": f_program.result(),
            "거래량": f_volume.result()
        }

    # 2. 주도주 스코어링 (가중치 적용)
    stock_scores = defaultdict(lambda: {"name": "", "score": 0, "reasons": []})
    
    weight_map = {
        "거래대금": 2, "프로그램": 2, # 가중치 2
        "조회순위": 1, "외국인": 1, "기관": 1, "거래량": 1 # 가중치 1
    }

    for reason, stock_set in all_leaders.items():
        weight = weight_map.get(reason, 1)
        for code, name in stock_set:
            stock_scores[code]["name"] = name
            stock_scores[code]["score"] += weight
            stock_scores[code]["reasons"].append(reason)

    # 3. 스코어 3점 이상 '주도주' 필터링 및 정렬
    leader_stocks = []
    for code, data in stock_scores.items():
        if data["score"] >= 3: 
            leader_stocks.append({
                "code": code,
                "name": data["name"],
                "score": data["score"],
                "reasons": data["reasons"]
            })
    
    leader_stocks.sort(key=lambda x: x["score"], reverse=True)
    print(f"         - [Leader] 주도주 집계 완료 (3점 이상: {len(leader_stocks)}개)")

    # 4. 주도 테마 집계 (종목명 포함)
    theme_scores = defaultdict(lambda: {"count": 0, "stocks": set()}) 
    
    if not stock_to_themes_lookup:
        print("         - [Leader] 'stock_to_themes_lookup'이 비어있어 테마 집계 불가.")
    else:
        for stock in leader_stocks:
            stock_code = stock["code"]
            stock_name = stock["name"]
            # main.py에서 매핑된 테마명(list)을 가져옴
            themes = stock_to_themes_lookup.get(stock_code, [])
            
            for theme_name in themes:
                theme_scores[theme_name]["count"] += 1
                theme_scores[theme_name]["stocks"].add(stock_name)
                
    leader_themes_list = []
    for theme_name, data in theme_scores.items():
        leader_themes_list.append({
            "name": theme_name,
            "count": data["count"],
            "stocks": sorted(list(data["stocks"]))
        })
        
    leader_themes_list.sort(key=lambda x: x["count"], reverse=True)
    
    print(f"         - [Leader] 주도 테마 집계 완료 ( {len(leader_themes_list)}개 테마 )")

    # [leader_report.py 맨 아래 부분 수정]
    # 5. HTML 생성 및 반환
    print("         - [Leader] HTML 팝업 생성...")
    popup_html = _build_html_popup(leader_stocks, leader_themes_list)
    return popup_html, leader_stocks  # <-- 기존 return _build_html_popup(...) 대신 튜플로 반환