# === 실시간 주도 테마맵 V7.2 (전종목 테마 마스터 연동 + 수동 테마 종목명 주석 완비) ===
import requests
import json
import time
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime, timedelta
import traceback
import importlib
import math
import subprocess
import os
import re

from leader_report import generate_leader_report_html
from postit_widget import generate_postit_html

# 시간대 고정: GitHub Actions(UTC)에서도 한국 시간 기준으로 동작하게 한다.
os.environ.setdefault("TZ", "Asia/Seoul")
try:
    time.tzset()
except AttributeError:
    pass  # Windows에는 tzset이 없음 (로컬은 시스템 시간대 사용)

# 설정: 환경변수(GitHub Secrets) 우선, 없으면 기존 config.py 방식 유지.
# 비밀값은 어떤 경우에도 로그에 출력하지 않는다.
try:
    from config import host_url, app_key, app_secret
    from config import naver_client_id, naver_client_secret
except ImportError:
    host_url = app_key = app_secret = ""
    naver_client_id = naver_client_secret = ""

host_url = os.environ.get("HOST_URL") or host_url or "https://api.kiwoom.com"
app_key = os.environ.get("KIWOOM_APP_KEY") or app_key
app_secret = os.environ.get("KIWOOM_APP_SECRET") or app_secret
naver_client_id = os.environ.get("NAVER_CLIENT_ID") or naver_client_id
naver_client_secret = os.environ.get("NAVER_CLIENT_SECRET") or naver_client_secret

if not app_key or not app_secret:
    print("🚨 키움 앱키/시크릿이 없습니다. 환경변수(KIWOOM_APP_KEY/KIWOOM_APP_SECRET) 또는 config.py를 확인하세요.")
    exit(1)

try:
    from login import TOKEN_FILE
except ImportError:
    TOKEN_FILE = os.environ.get("TOKEN_FILE", "token.dat")

# === GitHub Pages 및 마스터 테마 파일 설정 ===
# Actions에서는 현재 폴더(체크아웃된 저장소), 로컬에서는 기존 경로를 쓴다.
GIT_REPO_PATH = (
    os.environ.get("THEME_REPO_PATH")
    or (os.getcwd() if os.path.isdir(os.path.join(os.getcwd(), ".git")) else None)
    or ("D:/blash/theme_viewer" if os.path.isdir("D:/blash/theme_viewer") else os.getcwd())
)

# 거래대금 필터 임계값(백만원 단위). 장 초반에는 낮춰 종목이 너무 적게 잡히지 않게 한다.
# 환경변수로 조정 가능. 기본: 09:30 전 50억, 10:00 전 100억, 11:00 전 200억, 이후 300억(기존값).
MIN_VALUE_SCHEDULE = [
    ("09:30", int(os.environ.get("THEME_MIN_VALUE_0930", "5000"))),
    ("10:00", int(os.environ.get("THEME_MIN_VALUE_1000", "10000"))),
    ("11:00", int(os.environ.get("THEME_MIN_VALUE_1100", "20000"))),
    ("24:00", int(os.environ.get("THEME_MIN_VALUE_DEFAULT", "30000"))),
]

def current_min_value_million(now=None):
    """현재 시각 기준 거래대금 하한(백만원)."""
    now = now or datetime.now()
    hhmm = now.strftime("%H:%M")
    for limit_time, value in MIN_VALUE_SCHEDULE:
        if hhmm < limit_time:
            return value
    return MIN_VALUE_SCHEDULE[-1][1]

# Actions 등 하루만 돌고 종료해야 하는 환경: 이 시각 이후 루프 종료 (예: "15:40").
# 비어 있으면 기존처럼 계속 돈다(로컬 상시 실행).
EXIT_AFTER = os.environ.get("THEME_EXIT_AFTER", "").strip()
HTML_FILENAME_BASE = "realtime_theme_supply"
HTML_FILENAME_IN_REPO = os.path.join(GIT_REPO_PATH, f"{HTML_FILENAME_BASE}.html")
POSTIT_FILENAME_IN_REPO = os.path.join(GIT_REPO_PATH, "postit_widget.html")
ALL_THEME_MAP_FILE = "all_theme_map.json"
# ============================================

supply_trend_data = {
    "KOSPI": [],
    "KOSDAQ": []
}
last_trend_reset_date = None

initial_supply_values = {
    "KOSPI": None,
    "KOSDAQ": None
}

# ==================================
# [1.5단계] 대형주 고정 목록 및 수동 테마 맵
# ==================================
SEMICON_LARGE_CAP_CODES = {'005930', '000660'}

KOSPI_100_CODES = {
    '005930', '000660', '373220', '207940', '005380', '000270', '068270', '005490',
    '035420', '051910', '006400', '105560', '028260', '012330', '055550', '003670',
    '035720', '096770', '066570', '015760', '032830', '000810', '003490', '011200',
    '086790', '033780', '011170', '010130', '034730', '009150', '011790', '003550',
    '036570', '017670', '000720', '047810', '009830', '004170', '008770', '004020',
    '010950', '000100', '001450', '016360', '002790', '024110', '032640', '005830',
    '071050', '003230', '326030', '007070', '010140', '034220', '011070', '000080',
    '001740', '023530', '002380', '005180', '278470', '011780', '028670', '018880',
    '111770', '029780', '001040', '001800', '007310', '006360', '000210', '006120',
    '004990', '008930', '008060', '012450', '034020', '329180', '009540', '402340',
    '000120', '138040', '042700', '323410', '010620', '036460', '000150', '018260',
    '006800', '001550', '373010', '028050', '066970',
}

KOSDAQ_50_CODES = {
    '247540', '068760', '196170', '086520', '028300', '403870', '048290', '035900',
    '440110', '095700', '214150', '263750', '290650', '253450', '041510', '027410',
    '049720', '058470', '140410', '039030', '393890', '086900', '035760', '034230',
    '214370', '112040', '277810',
    '084850', '258210',
    '053300', '040300', '357780',
    '348150',
    '095660', '137400', '078600', '314130',
    '264660', '121600', '036930', '078340', '094840', '067310',
}

KOSPI_100_FILTERED = KOSPI_100_CODES - SEMICON_LARGE_CAP_CODES

MANUAL_THEME_MAP = {
    # === 2차전지 (소재/완제품 분리) ===
    '051910': ['2차전지_소재(양극화물질등)'],  # LG화학
    '086520': ['2차전지_소재(양극화물질등)'],  # 에코프로
    '247540': ['2차전지_소재(양극화물질등)'],  # 에코프로비엠
    '450080': ['2차전지_소재(양극화물질등)'],  # 에코프로머티
    '005490': ['2차전지_소재(양극화물질등)'],  # POSCO홀딩스
    '431410': ['2차전지_소재(양극화물질등)'],  # 엠플러스
    '457190': ['2차전지_소재(양극화물질등)'],  # 이수스페셜티케미컬
    '011500': ['2차전지_소재(양극화물질등)'],  # 한농화성
    '452450': ['2차전지_소재(양극화물질등)'],  # 피아이이
    '020150': ['2차전지_소재(양극화물질등)'],  # 롯데에너지머티리얼즈
    '336370': ['2차전지_소재(양극화물질등)', 'AMOLED_소재'],  # 솔루스첨단소재
    '393970': ['2차전지_소재(양극화물질등)'],  # 대진첨단소재
    '001390': ['2차전지_소재(양극화물질등)', '대북주'],  # KG케미칼
    '348370': ['2차전지_소재(양극화물질등)'],  # 엔켐
    '220260': ['2차전지_소재(양극화물질등)', '화학/정밀화학'],  # 켐트로스
    '417010': ['2차전지_소재(양극화물질등)', '화학/정밀화학'],  # 나노팀
    '452400': ['2차전지_소재(양극화물질등)'],  # 민테크
    '018470': ['비철금속주', '2차전지_소재(양극화물질등)'],  # 조일알미늄
    '222080': ['2차전지_소재(양극화물질등)'],  # 씨아이에스
    '378340': ['2차전지_소재(양극화물질등)'],  # 필에너지
    '267320': ['2차전지_소재(양극화물질등)', 'AMOLED_소재'],  # 나인테크
    '006110': ['2차전지_소재(양극화물질등)'],  # 삼아알미늄
    '098070': ['2차전지_소재(양극화물질등)'],  # 한빛레이저
    '278280': ['2차전지_소재(양극화물질등)'],  # 천보
    '002710': ['2차전지_소재(양극화물질등)'],  # TCC스틸
    '005950': ['2차전지_소재(양극화물질등)'],  # 이수화학
    '419050': ['2차전지_소재(양극화물질등)'],  # 새빗켐
    '101360': ['2차전지_소재(양극화물질등)'],  # 에코앤드림
    '373220': ['2차전지_완제품'],  # LG에너지솔루션
    '006400': ['2차전지_완제품'],  # 삼성SDI
    '066970': ['2차전지_소재(양극화물질등)'],  # 엘앤에프

    # 003. 호텔/리조트
    '006730': ['호텔/리조트'],  # 서부T&D

    # 순수 엔터테인먼트
    '041510': ['엔터테인먼트'],  # 에스엠
    '035900': ['엔터테인먼트'],  # JYP Ent.
    '122870': ['엔터테인먼트'],  # 와이지엔터테인먼트
    '352820': ['엔터테인먼트'],  # 하이브
    '228670': ['엔터테인먼트'],  # 레이
    '458350': ['엔터테인먼트'],  # 에스엠씨지

    # 004. 통신 장비 및 인프라
    '138080': ['5G(5세대 이동통신)'],  # 오이솔루션
    '321370': ['5G(5세대 이동통신)', '방위산업'],  # 센서뷰
    '380540': ['5G(5세대 이동통신)'],  # 옵티코어
    '230240': ['5G(5세대 이동통신)'],  # 에치에프알
    '115440': ['5G(5세대 이동통신)'],  # 우리넷
    '065440': ['5G(5세대 이동통신)'],  # 이루온
    '100590': ['5G(5세대 이동통신)'],  # 머큐리
    '215790': ['5G(5세대 이동통신)'],  # 이노인스트루먼트
    '056360': ['5G(5세대 이동통신)'],  # 코위버
    '072950': ['5G(5세대 이동통신)'],  # 빛샘전자
    '327260': ['5G(5세대_이동통신)'],  # RF머트리얼즈
    '010170': ['5G(5세대 이동통신)'],  # 대한광통신

    # 005. 카지노/여행
    '032350': ['카지노/여행'],  # 롯데관광개발
    '204620': ['카지노/여행', '화장품'],  # 글로벌텍스프리
    '104620': ['카지노/여행'],  # 노랑풍선
    '000650': ['카지노/여행'],  # 천일고속
    '084670': ['카지노/여행'],  # 동양고속
    '180640': ['카지노/여행'],  # 한진칼

    # 006. 로봇_지능형
    '454910': ['로봇_지능형'],  # 두산로보틱스
    '108490': ['로봇_지능형'],  # 로보티즈
    '277810': ['로봇_지능형'],  # 레인보우로보틱스
    '388720': ['로봇_지능형'],  # 유일로보틱스
    '466100': ['로봇_지능형'],  # 클로봇
    '215600': ['로봇_지능형'],  # 신라젠
    '117730': ['로봇_지능형'],  # 티로보틱스
    '478350': ['로봇_지능형'],  # 뉴로메카
    '058610': ['로봇_지능형'],  # 에스피지
    '486990': ['로봇_지능형'],  # 노타
    '322180': ['로봇_지능형'],  # LS티라유텍
    '459510': ['로봇_지능형'],  # 나우로보틱스
    '413630': ['로봇_지능형'],  # 씨메스
    '299170': ['로봇_지능형'],  # 더블유에스아이
    '381620': ['로봇_지능형'],  # 제우스
    '061090': ['로봇_지능형'],  # 세원물산
    '437730': ['로봇_지능형'],  # 삼현
    '160190': ['로봇_지능형'],  # 하이젠알앤엠
    '460940': ['로봇_지능형'],  # 피아이이
    '008830': ['로봇_지능형'],  # 대동기어
    '079900': ['로봇_지능형'],  # 전진건설로봇
    '319400': ['로봇_지능형'],  # 현대무벡스
    '140670': ['로봇_지능형'],  # 알에스오토메이션
    '264850': ['로봇_지능형'],  # 이랜시스
    '474650': ['로봇_지능형'],  # 엠오티
    '491000': ['로봇_지능형'],  # 브이엠
    '317830': ['로봇_지능형'],  # 에스피시스템스
    '012200': ['로봇_지능형'],  # 계양전기
    '475580': ['로봇_지능형'],  # 에스오에스랩
    '389500': ['로봇_지능형'],  # 에스비비테크
    '270660': ['로봇_지능형'],  # 에브리봇
    '348340': ['로봇_지능형'],  # 뉴로메카
    '138360': ['로봇_지능형'],  # 협진
    '059120': ['로봇_지능형'],  # 아진엑스텍
    '439960': ['로봇_지능형'],  # 에이아이코리아
    '477850': ['로봇_지능형'],  # 케이엔알시스템
    '232680': ['로봇_지능형'],  # 라온로보틱스
    '396300': ['로봇_지능형'],  # 세아메카닉스
    '468670': ['로봇_지능형'],  # 대동로보틱스
    '471800': ['로봇_지능형'],  # 제닉스로보틱스
    '199430': ['로봇_지능형', '기계_건설기계'],  # 케이엔알시스템
    '060280': ['로봇_지능형', 'U-헬스케어'],  # 큐렉소
    '215100': ['로봇_지능형', '엔젤산업'],  # 로보로보
    '455900': ['로봇_지능형', 'U-헬스케어'],  # 엔젤로보틱스
    '079370': ['반도체_전공정장비', '로봇_지능형'],  # 제우스
    '000490': ['기계_건설기계', '로봇_지능형'],  # 대동
    '217500': ['로봇_지능형', '반도체_후공정'],  # 러셀
    '464080': ['자율주행', '로봇_지능형'],  # 에스오에스랩

    # 007. 그린카_하이브리드카/전기차
    '307950': ['그린카_하이브리드카/전기차'],  # 현대오토에버
    '005380': ['그린카_하이브리드카/전기차'],  # 현대차
    '450140': ['그린카_하이브리드카/전기차'],  # 코오롱모빌리티그룹
    '006660': ['그린카_하이브리드카/전기차'],  # 삼성공조
    '125490': ['그린카_하이브리드카/전기차'],  # 한라캐스트
    '204320': ['그린카_하이브리드카/전기차', '로봇_지능형'],  # HL만도
    '370090': ['그린카_하이브리드카/전기차', '자율주행차'],  # 퓨런티어
    '033530': ['그린카_하이브리드카/전기차'],  # SJG세종
    '010580': ['그린카_하이브리드카/전기차'],  # 지코
    '011690': ['그린카_하이브리드카/전기차', '신약개발/기술수출'],  # 와이투솔루션
    '053700': ['그린카_하이브리드카/전기차'],  # 삼보모터스
    '005387': ['그린카_하이브리드카/전기차'],  # 현대차2우B
    '128540': ['그린카_하이브리드카/전기차'],  # 에코캡
    '003620': ['그린카_하이브리드카/전기차'],  # KG모빌리티
    '012210': ['그린카_하이브리드카/전기차', '철강'],  # 삼미금속
    '009900': ['그린카_하이브리드카/전기차'],  # 명신산업
    '017860': ['그린카_하이브리드카/전기차'],  # DS단석
    '382900': ['그린카_하이브리드카/전기차'],  # 유라테크
    '089980': ['그린카_하이브리드카/전기차', '태양광에너지'],  # 상아프론테크
    '001780': ['그린카_하이브리드카/전기차'],  # 알루코
    '354320': ['그린카_하이브리드카/전기차'],  # 알멕

    # === 바이오/신약 ===
    '347850': ['바이오_바이오시밀러/베터'],  # 디앤디파마텍
    '196170': ['바이오_바이오시밀러/베터'],  # 알테오젠
    '009420': ['바이오_바이오시밀러/베터'],  # 한올바이오파마
    '249420': ['바이오_바이오시밀러/베터'],  # 일동제약
    '298380': ['바이오_바이오시밀러/베터'],  # 에이비엘바이오
    '000250': ['바이오_바이오시밀러/베터'],  # 삼천당제약
    '456070': ['바이오_바이오시밀러/베터'],  # 삼익제약
    '145020': ['바이오_바이오시밀러/베터'],  # 휴젤

    '302440': ['바이오_진단/백신'],  # SK바이오사이언스
    '468530': ['바이오_진단/백신'],  # 프로티나
    '220100': ['바이오_진단/백신'],  # 퓨쳐켐
    '494120': ['바이오_진단/백신'],  # 큐리옥스바이오시스템즈
    '068330': ['바이오_진단/백신'],  # 일신바이오
    '253840': ['바이오_진단/백신'],  # 수젠텍
    '221800': ['바이오_진단/백신'],  # 유투바이오
    '176750': ['바이오_진단/백신'],  # 듀켐바이오
    '142280': ['바이오_진단/백신'],  # 녹십자엠에스
    '386380': ['바이오_진단/백신'],  # 젠큐릭스

    '047920': ['신약개발/기술수출'],  # HLB제약
    '141080': ['신약개발/기술수출'],  # 리가켐바이오
    '087010': ['신약개발/기술수출'],  # 펩트론
    '226950': ['신약개발/기술수출'],  # 올릭스
    '004560': ['신약개발/기술수출'],  # 현대비앤지스틸
    '456160': ['신약개발/기술수출'],  # 지투지바이오
    '389470': ['신약개발/기술수출'],  # 인벤티지랩
    '310210': ['신약개발/기술수출'],  # 보로노이
    '138610': ['신약개발/기술수출'],  # 나이벡
    '278650': ['신약개발/기술수출'],  # HLB바이오스텝
    '464290': ['신약개발/기술수출'],  # 에임드바이오
    '014950': ['신약개발/기술수출'],  # 아이티센
    '199800': ['신약개발/기술수출'],  # 툴젠
    '082270': ['신약개발/기술수출'],  # 젬백스
    '235980': ['신약개발/기술수출'],  # 메드팩토
    '397030': ['신약개발/기술수출'],  # 에이프릴바이오
    '950160': ['신약개발/기술수출'],  # 코오롱티슈진
    '007390': ['신약개발/기술수출'],  # 네이처셀
    '476060': ['신약개발/기술수출'],  # 온코닉테라퓨틱스
    '424870': ['신약개발/기술수출'],  # 이엔셀
    '287840': ['신약개발/기술수출'],  # 유틸렉스
    '195990': ['신약개발/기술수출'],  # 에이비프로바이오
    '039200': ['신약개발/기술수출'],  # 오스코텍
    '069620': ['신약개발/기술수출'],  # 대웅제약
    '237690': ['신약개발/기술수출'],  # 에스티팜
    '950250': ['신약개발/기술수출'],  # 소마젠
    '004310': ['신약개발/기술수출'],  # 현대약품
    '475830': ['신약개발/기술수출'],  # 오름테라퓨틱
    '001360': ['신약개발/기술수출'],  # 삼성제약
    '358570': ['신약개발/기술수출'],  # 지아이이노베이션
    '464490': ['신약개발/기술수출'],  # 아이엠바이오로직스
    '330350': ['신약개발/기술수출'],  # 위더스제약
    '002800': ['신약개발/기술수출'],  # 신신제약
    '067290': ['신약개발/기술수출'],  # JW신약
    '308080': ['신약개발/기술수출'],  # 바이젠셀
    '223250': ['신약개발/기술수출'],  # 드림씨아이에스
    '476830': ['신약개발/기술수출'],  # 알지노믹스
    '195940': ['신약개발/기술수출'],  # HK이노엔
    '048410': ['신약개발/기술수출'],  # 현대바이오
    '187660': ['신약개발/기술수출'],  # 현대ADM
    '009290': ['신약개발/기술수출'],  # 광동제약
    '309710': ['신약개발/기술수출'],  # 아이큐어
    '067080': ['신약개발/기술수출'],  # 대화제약
    '229000': ['신약개발/기술수출'],  # 젠큐릭스
    '115180': ['신약개발/기술수출'],  # 큐리언트
    '041910': ['신약개발/기술수출'],  # 에이치엘비파나진
    '307750': ['신약개발/기술수출'],  # 국전약품
    '445680': ['신약개발/기술수출'],  # 큐리옥스바이오시스템즈
    '261780': ['신약개발/기술수출'],  # 차백신연구소
    '214390': ['신약개발/기술수출'],  # 경보제약
    '493280': ['신약개발/기술수출'],  # 아델
    '003000': ['신약개발/기술수출'],  # 부광약품
    '086450': ['신약개발/기술수출'],  # 동국제약
    '019170': ['신약개발/기술수출'],  # 신풍제약
    '299660': ['신약개발/기술수출'],  # 셀리드
    '005250': ['신약개발/기술수출'],  # 녹십자홀딩스
    '005500': ['신약개발/기술수출'],  # 삼진제약
    '950260': ['신약개발/기술수출'],  # 네오이뮨텍
    '498150': ['신약개발/기술수출'],  # 인투셀

    # 011. 조선
    '272210': ['조선_Eco선'],  # 한화시스템
    '460930': ['조선_Eco선'],  # 현대힘스
    '439260': ['조선_Eco선'],  # 대한조선
    '075580': ['조선_Eco선'],  # 세진중공업
    '443060': ['조선_Eco선'],  # HD현대마린솔루션
    '071970': ['조선_Eco선'],  # HD현대마린엔진
    '085310': ['조선_Eco선'],  # 엔케이
    '267250': ['조선_Eco선'],  # HD현대
    '108380': ['조선_Eco선'],  # 대양전기공업

    # 012. SNS(Social Network Service)
    '352820': ['SNS(Social Network Service)'],  # 하이브
    '035900': ['SNS(Social Network Service)'],  # JYP Ent.
    '035420': ['SNS(Social Network Service)'],  # NAVER
    '035720': ['SNS(Social Network Service)'],  # 카카오
    '259960': ['SNS(Social Network Service)'],  # 크래프톤
    '230360': ['SNS(Social Network Service)'],  # 에코마케팅
    '376300': ['SNS(Social Network Service)'],  # 디어유
    '251270': ['SNS(Social Network Service)'],  # 넷마블
    '293490': ['SNS(Social Network Service)'],  # 카카오게임즈
    '201490': ['SNS(Social Network Service)'],  # 미투온
    '010470': ['SNS(Social Network Service)'],  # 오리콤
    '181710': ['SNS(Social Network Service)', 'SI(시스템통합)'],  # NHN

    # 013. 방위산업
    '000880': ['방위산업'],  # 한화
    '012450': ['방위산업'],  # 한화에어로스페이스
    '064350': ['방위산업'],  # 현대로템
    '079550': ['방위산업'],  # LIG넥스원
    '484590': ['방위산업'],  # 삼양컴텍
    '488900': ['방위산업'],  # 비츠로넥스텍
    '225190': ['방위산업'],  # 삼양컴텍
    '218410': ['방위산업'],  # RFHIC
    '474610': ['방위산업'],  # RF시스템즈
    '077970': ['방위산업'],  # STX엔진

    # 014. 우주항공
    '478340': ['우주항공'],  # 나라스페이스테크놀로지
    '274090': ['우주항공'],  # 켄코아에어로스페이스
    '462350': ['우주항공'],  # 이노스페이스
    '189300': ['우주항공'],  # 인텔리안테크
    '474170': ['우주항공'],  # 루미르
    '368770': ['우주항공', '방위산업'],  # 컨텍
    '288180': ['우주항공'],  # 쎄트렉아이
    '451760': ['우주항공'],  # 컨텍
    '211270': ['우주항공'],  # AP위성
    '271160': ['우주항공'],  # 파이버프로

    # 015. 원자력_기자재
    '114190': ['원자력_기자재'],  # 강원에너지
    '006910': ['원자력_기자재'],  # 보성파워텍
    '034020': ['원자력_기자재'],  # 두산에너빌리티
    '052690': ['원자력_기자재'],  # 한전기술
    '250060': ['원자력_기자재'],  # 모비스
    '032820': ['원자력_기자재'],  # 우리기술
    '011700': ['원자력_기자재'],  # 한신기계
    '130660': ['원자력_기자재'],  # 한전산업
    '051600': ['원자력_기자재'],  # 한전KPS
    '294630': ['원자력_기자재'],  # 서남
    '046120': ['원자력_기자재'],  # 오르비텍
    '456700': ['원자력_기자재'],  # 아크릴

    # 016. 스마트 그리드
    '417200': ['스마트 그리드'],  # LS머트리얼즈
    '042940': ['스마트 그리드'],  # 상지건설
    '267260': ['스마트 그리드'],  # HD현대일렉트릭
    '298040': ['스마트 그리드'],  # 효성중공업
    '010120': ['스마트 그리드'],  # LS ELECTRIC
    '060370': ['스마트 그리드'],  # LS마린솔루션
    '229640': ['스마트 그리드'],  # LS에코에너지
    '062040': ['스마트 그리드'],  # 산일전기
    '001440': ['스마트 그리드'],  # 대한전선
    '103590': ['스마트 그리드'],  # 일진전기
    '006340': ['스마트 그리드'],  # 대원전선
    '199820': ['스마트 그리드'],  # 제룡산업
    '017510': ['스마트 그리드'],  # 세명전기
    '015760': ['스마트 그리드'],  # 한국전력
    '388050': ['스마트 그리드'],  # 지투파워
    '033100': ['스마트 그리드'],  # 제룡전기
    '487570': ['스마트 그리드'],  # 에이치브이엠
    '000500': ['스마트 그리드'],  # 가온전선
    '178320': ['스마트 그리드'],  # 서진시스템
    '452280': ['스마트 그리드', '풍력에너지'],  # 한선엔지니어링
    '082920': ['스마트 그리드', '우주항공'],  # 비츠로테크
    '037030': ['스마트 그리드', '태양광에너지'],  # 파워넷
    '147830': ['스마트 그리드'],  # 제룡전기
    '007610': ['스마트 그리드'],  # 선도전기
    '024840': ['스마트 그리드'],  # KBI메탈
    '126730': ['스마트 그리드'],  # 코콤

    # 017. 태양광/신재생
    '322000': ['태양광에너지'],  # HD현대에너지솔루션
    '336260': ['온실가스배출저감'],  # 두산퓨얼셀
    '270520': ['온실가스배출저감'],  # 지오릿에너지
    '119850': ['온실가스배출저감'],  # 지엔씨에너지
    '383310': ['온실가스배출저감'],  # 에코프로에이치엔
    '126340': ['온실가스배출저감'],  # 비나텍
    '475150': ['풍력에너지', '태양광에너지'],  # SK이터닉스
    '112610': ['풍력에너지'],  # 씨에스윈드
    '389260': ['풍력에너지', '태양광에너지'],  # 대명에너지
    '282720': ['풍력에너지'],  # 금양그린파워

    # 018. 화장품
    '278470': ['화장품'],  # 에이피알
    '256840': ['화장품'],  # 한국비엔씨
    '483650': ['화장품'],  # 달바글로벌
    '950140': ['화장품'],  # 잉글우드랩
    '241710': ['화장품'],  # 코스메카코리아
    '257720': ['화장품'],  # 실리콘투
    '214450': ['화장품'],  # 파마리서치
    '192820': ['화장품'],  # 코스맥스
    '451250': ['화장품'],  # 아우딘퓨쳐스
    '435570': ['화장품'],  # 삐아
    '018250': ['화장품'],  # 애경산업
    '439090': ['화장품'],  # 마녀공장
    '250030': ['화장품'],  # 제닉

    # 019. 대북주
    '047770': ['대북주'],  # 코데즈컴바인
    '025980': ['대북주'],  # 아난티
    '033340': ['대북주'],  # 좋은사람들
    '070960': ['대북주'],  # 용평리조트
    '007110': ['대북주'],  # 일신석재
    '009270': ['대북주'],  # 신원
    '114450': ['대북주'],  # KPX생명과학
    '017800': ['대북주'],  # 현대엘리베이터
    '003310': ['대북주'],  # 대호에이엘
    '025860': ['비료', '음식료업'],  # 남해화학
    '006890': ['음식료업'],  # 태경케미컬
    '004650': ['음식료업'],  # 창해에탄올

    # 020. 포장(패키징)
    '014970': ['포장(패키징)'],  # 삼륭물산
    '003720': ['포장(패키징)'],  # 삼영화학
    '272550': ['포장(패키징)', '화학/정밀화학'],  # 삼양패키징
    '014160': ['포장(패키징)'],  # 대영포장
    '009580': ['포장(패키징)'],  # 무림P&P

    # 021. 유통/리테일
    '139480': ['유통'],  # 이마트
    '452260': ['유통'],  # 한화갤러리아
    '306040': ['유통'],  # 에스제이그룹
    '000050': ['유통'],  # 경방
    '347700': ['유통'],  # 핌스
    '093240': ['유통'],  # 형지엘리트

    # 022. 건설기계 및 에너지
    '267270': ['기계_건설기계'],  # HD현대건설기계
    '255220': ['기계_건설기계'],  # SG
    '317850': ['기계_건설기계'],  # 대모
    '004090': ['LPG(액화석유가스)'],  # 한국석유
    '024060': ['LPG(액화석유가스)'],  # 흥구석유
    '014530': ['LPG(액화석유가스)'],  # 극동유화
    '000440': ['LPG(액화석유가스)'],  # 중앙에너비스
    '001250': ['LPG(액화석유가스)'],  # GS글로벌
    '039610': ['LPG(액화석유가스)'],  # 화성밸브

    # 023. 건설 인프라
    '375500': ['건설', '원자력_기자재'],  # DL이앤씨
    '002780': ['건설'],  # 진흥기업
    '053690': ['건설'],  # 한미글로벌
    '037440': ['건설'],  # 희림
    '002990': ['건설'],  # 금호건설
    '079650': ['건설'],  # 서산
    '109610': ['건설'],  # 에스와이
    '028050': ['건설', '온실가스배출저감'],  # 삼성E&A

    # 024. 자율주행/IT 보안 및 소프트웨어
    '331740': ['자율주행', '정보보안'],  # 엣지파운드리
    '298830': ['자율주행', 'SI(시스템통합)'],  # 슈어소프트테크
    '488280': ['정보보안', 'SI(시스템통합)'],  # 케이씨에스
    '489790': ['정보보안'],  # 한싹
    '356680': ['양자암호', '정보보안'],  # 엑스게이트
    '158430': ['정보보안'],  # 아톤
    '456010': ['정보보안'],  # 아이씨티케이
    '430690': ['정보보안'],  # 한싹
    '203650': ['정보보안'],  # 드림시큐리티
    '115500': ['양자암호', '정보보안'],  # 케이씨에스
    '411080': ['정보보안'],  # 샌즈랩
    '042510': ['정보보안'],  # 라온시큐어
    '263860': ['정보보안'],  # 지니언스
    '340810': ['정보보안'],  # 시큐센
    '446840': ['정보보안'],  # 모니터랩
    '150900': ['정보보안', 'SI(시스템통합)'],  # 파수
    '041460': ['정보보안', 'SI(시스템통합)'],  # 한국전자인증
    '067920': ['정보보안'],  # 이글루
    '053800': ['정보보안'],  # 안랩
    '465480': ['정보보안', 'SI(시스템통합)'],  # 인스피언
    '136540': ['정보보안'],  # 윈스테크넷
    '042000': ['SI(시스템통합)', 'SNS(Social Network Service)'],  # 카페24

    # 025. 핀테크 및 금융 플랫폼
    '373010': ['SI(시스템통합)'],  # 케이뱅크
    '064400': ['SI(시스템통합)'],  # LG씨엔에스
    '402340': ['SI(시스템통합)'],  # SK스퀘어
    '093320': ['SI(시스템통합)'],  # 케이아이엔엑스
    '088340': ['SI(시스템통합)'],  # 유라클
    '140430': ['SI(시스템통합)'],  # 카티스
    '234340': ['SI(시스템통합)'],  # 헥토파이낸셜
    '462860': ['SI(시스템통합)'],  # 더존비즈온
    '124500': ['SI(시스템통합)'],  # 아이티센글로벌
    '377300': ['SI(시스템통합)'],  # 카카오페이
    '279570': ['SI(시스템통합)'],  # 케이사인
    '357880': ['SI(시스템통합)'],  # 비트나인
    '408470': ['SI(시스템통합)'],  # 한싹
    '393210': ['SI(시스템통합)'],  # 토마토시스템
    '267850': ['SI(시스템통합)'],  # 아시아나IDT
    '443670': ['SI(시스템통합)'],  # 에스피소프트

    # 026. 메타버스 및 콘텐츠
    '389140': ['메타버스(Metaverse)'],  # 맥스트
    '242040': ['메타버스(Metaverse)'],  # 웰바이오텍
    '039980': ['메타버스(Metaverse)'],  # 리노스

    # 027. 지주사
    '001430': ['철강', '지주사'],  # 세아베스틸지주
    '003380': ['식품', '지주사'],  # 하림지주
    '001520': ['건설기계', '지주사'],  # 동양
    '316140': ['은행', '지주사'],  # 우리금융지주
    '005810': ['방위산업', '지주사'],  # 풍산홀딩스
    '300080': ['SI(시스템통합)'],  # 플리토

    # 028. 금융 및 보험
    '085620': ['생명보험', '지주사'],  # 미래에셋생명

    # 029. 음식료 및 가공식품
    '248170': ['음식료/담배'],  # 지에프씨생명과학
    '007540': ['음식료/담배'],  # 샘표
    '290720': ['음식료/담배'],  # 푸드나무

    # 030. 철강 및 금속 소재
    '092790': ['철강'],  # 넥스틸
    '460860': ['철강'],  # 세아제강
    '058430': ['철강'],  # 포스코스틸리온
    '058730': ['철강'],  # 다스코
    '053260': ['철강'],  # 금강철강

    # === 벤처캐피탈(VC) 및 투자사 통합 ===
    '027360': ['투자사(개별)', '가상화폐(비트코인 등)'],  # 아주IB투자
    '100790': ['투자사(개별)', '가상화폐(비트코인 등)'],  # 미래에셋벤처투자
    '041190': ['투자사(개별)', '가상화폐(비트코인 등)'],  # 우리기술투자
    '027040': ['투자사(개별)'],  # 서울전자통신
    '030350': ['투자사(개별)'],  # 드래곤플라이
    '038160': ['투자사(개별)'],  # 팍스넷
    '241520': ['창업투자', '투자사(개별)'],  # DSC인베스트먼트
    '293580': ['창업투자', '투자사(개별)'],  # 나우IB
    '289080': ['창업투자', '투자사(개별)'],  # SV인베스트먼트
    '452300': ['창업투자', '투자사(개별)'],  # 캡스톤파트너스

    # 화학
    '012610': ['화학/정밀화학'],  # 경인양행
    '125020': ['화학/정밀화학'],  # 테라사이언스
    '000390': ['화학/정밀화학'],  # 삼화페인트
    '489500': ['화학/정밀화학'],  # 엘케이켐
    '493330': ['화학/정밀화학'],  # 아이티켐
    '298020': ['화학/정밀화학'],  # 효성티앤씨
    '340440': ['화학/정밀화학'],  # 세림B&G
    '003780': ['화학/정밀화학'],  # 진양산업

    # === 출산/육아 ===
    '403850': ['출산장려정책'],  # 웅진씽크빅
    '487580': ['출산장려정책'],  # 에르코스
    '013990': ['출산장려정책'],  # 아가방컴퍼니
    '159580': ['출산장려정책'],  # 제로투세븐
    '031390': ['출산장려정책'],  # 녹십자셀
    '225330': ['출산장려정책'],  # 씨엠에스에듀

    # 015. U-헬스케어 (의료AI)
    '380550': ['U-헬스케어'],  # 뉴로핏
    '476080': ['U-헬스케어'],  # 씨어스테크놀로지
    '382150': ['U-헬스케어'],  # 온코크로스
    '328130': ['U-헬스케어'],  # 루닛
    '376900': ['U-헬스케어'],  # 로킷헬스케어
    '376930': ['U-헬스케어'],  # 노을
    '226330': ['U-헬스케어'],  # 신테카바이오
    '394800': ['U-헬스케어'],  # 쓰리빌리언
    '208370': ['U-헬스케어'],  # 셀바스헬스케어
    '458870': ['U-헬스케어'],  # 씨어스테크놀로지
    '039860': ['U-헬스케어'],  # 나노엔텍
    '290690': ['U-헬스케어'],  # 소룩스
    '394420': ['U-헬스케어'],  # 딥노이드
    '100700': ['U-헬스케어'],  # 세운메디칼
    '336570': ['U-헬스케어'],  # 원텍
    '387690': ['U-헬스케어'],  # 비올
    '338220': ['U-헬스케어'],  # 뷰노
    '365660': ['U-헬스케어'],  # 아크릴

    # === 반도체/IT/PCB ===
    '240810': ['반도체_전공정장비'],  # 원익IPS
    '281820': ['반도체_전공정장비'],  # 케이씨텍
    '166090': ['반도체_전공정장비'],  # 하나머티리얼즈
    '066980': ['반도체_전공정장비'],  # 백금T&A
    '217590': ['반도체_전공정장비'],  # 티엠씨
    '295310': ['반도체_전공정장비'],  # 에이직랜드
    '039440': ['반도체_전공정장비'],  # 에스티아이
    '083450': ['반도체_전공정장비'],  # GST
    '195870': ['반도체_전공정장비', 'PCB(인쇄회로기판)'],  # 해성디에스
    '419080': ['반도체_전공정장비'],  # 레이저쎌
    '399720': ['반도체_전공정장비', 'SI(시스템통합)'],  # 가온칩스
    '200710': ['반도체_전공정장비', 'SI(시스템통합)'],  # 에이디테크놀로지
    '394280': ['반도체_전공정장비'],  # 오픈엣지테크놀로지
    '490470': ['반도체_전공정장비', 'SI(시스템통합)'],  # 세미파이브
    '319660': ['반도체_전공정장비'],  # 피에스케이
    '094360': ['반도체_전공정장비'],  # 칩스앤미디어
    '032940': ['지주사', '반도체_전공정장비'],  # 원익
    '101490': ['반도체_전공정장비', 'AMOLED_소재'],  # 에스앤에스텍
    '417840': ['반도체_전공정장비'],  # 저스템
    '448900': ['반도체_전공정장비'],  # 한국피아이엠
    '281740': ['반도체_전공정장비'],  # 레이크머티리얼즈
    '089970': ['반도체_전공정장비', '반도체_후공정'],  # 브이엠
    '402490': ['반도체_전공정장비', 'AMOLED_소재'],  # 그린리소스
    '036810': ['반도체_전공정장비', '반도체_후공정'],  # 에프에스티
    '062970': ['반도체_전공정장비', 'AMOLED_소재'],  # 한국첨단소재
    '046970': ['반도체_전공정장비', '양자암호'],  # 우리로
    '425040': ['반도체_전공정장비'],  # 티이엠씨
    '456040': ['반도체_전공정장비'],  # 오션인더블유
    '066310': ['반도체_전공정장비'],  # 큐에스아이
    '059090': ['반도체_전공정장비'],  # 미코
    '432720': ['반도체_전공정장비'],  # 퀄리타스반도체
    '183300': ['반도체_전공정장비'],  # 코미코
    '031330': ['반도체_전공정장비'],  # 에스에이엠티
    '036200': ['반도체_전공정장비'],  # 유니셈
    '122640': ['반도체_전공정장비'],  # 예스티
    '420770': ['반도체_전공정장비'],  # 기가비스
    '486510': ['반도체_전공정장비'],  # 쎄크
    '101530': ['반도체_전공정장비'],  # 글로벌에스엠
    '179880': ['반도체_전공정장비'],  # 코세스
    '144960': ['반도체_전공정장비'],  # 뉴파워프라즈마
    '345290': ['반도체_전공정장비'],  # 지아이에스
    '396470': ['반도체_전공정장비'],  # 워트

    '003160': ['반도체_후공정'],  # 디아이
    '067310': ['반도체_후공정'],  # 하나마이크론
    '459550': ['반도체_후공정'],  # 아이엠티
    '388210': ['반도체_후공정'],  # 씨엠티엑스
    '081180': ['반도체_후공정'],  # 쏘닉스
    '253590': ['반도체_후공정'],  # 네오셈
    '232140': ['반도체_후공정'],  # 와이씨
    '131970': ['반도체_후공정'],  # 두산테스나
    '168360': ['반도체_후공정', 'PCB(인쇄회로기판)'],  # 제너셈
    '272290': ['반도체_후공정', 'PCB(인쇄회로기판)'],  # 이녹스첨단소재
    '412350': ['반도체_후공정', '반도체_전공정장비'],  # 레이저쎌
    '092220': ['반도체_후공정', '그린카_하이브리드카/전기차'],  # KEC
    '017900': ['반도체_후공정', 'LED장비'],  # 광전자
    '452190': ['반도체_후공정'],  # 한미반도체(관련)
    '131290': ['반도체_후공정'],  # 티에스이
    '425420': ['반도체_후공정'],  # 티에프이
    '080580': ['반도체_후공정'],  # 오킨스전자
    '092870': ['반도체_후공정'],  # 엑시콘
    '064290': ['반도체_후공정'],  # 인텍플러스

    '011070': ['휴대폰_카메라'],  # LG이노텍
    '190510': ['휴대폰_카메라', '자율주행'],  # 나무가
    '493260': ['휴대폰_카메라'],  # 라온텍

    '234030': ['AMOLED_소재'],  # 와이엠씨
    '171090': ['AMOLED_소재'],  # 선익시스템
    '178920': ['AMOLED_소재'],  # PI첨단소재

    '161580': ['AMOLED_장비'],  # 필옵틱스
    '469610': ['AMOLED_장비'],  # 탑런토탈솔루션
    '321260': ['AMOLED_장비'],  # 프로이천
    '131760': ['AMOLED_장비'],  # 파인텍
    '078150': ['AMOLED_장비'],  # HB테크놀러지
    '066430': ['AMOLED_장비'],  # 아이로보틱스
    '457370': ['AMOLED_장비'],  # 핌스
    '441270': ['AMOLED_장비'],  # 파인엠텍

    '323280': ['PCB(인쇄회로기판)'],  # 태성
    '353200': ['PCB(인쇄회로기판)'],  # 대덕전자
    '222800': ['PCB(인쇄회로기판)'],  # 심텍
    '356860': ['PCB(인쇄회로기판)'],  # 티엘비
    '209640': ['PCB(인쇄회로기판)'],  # 화인써키트
    '332570': ['PCB(인쇄회로기판)'],  # 와이엠티

    # --- 계절 소비재 및 가전 ---
    '037070': ['일반가전'],  # 파세코
    '044340': ['일반가전'],  # 위닉스
}
print(f"          - [V5] 수동 테마 맵 로드: {len(MANUAL_THEME_MAP)}개 종목")


# ==================================
# 전종목 마스터 테마 JSON 로드 헬퍼
# ==================================
def load_master_theme_map():
    """build_all_themes.py가 생성한 전종목 테마 마스터 로드"""
    if not os.path.exists(ALL_THEME_MAP_FILE):
        return None
    try:
        with open(ALL_THEME_MAP_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        theme_to_stocks = data.get("theme_to_stocks", {})
        converted_map = {}
        for t_name, stk_list in theme_to_stocks.items():
            converted_map[t_name] = [item["code"] for item in stk_list if item.get("code")]
        print(f"✅ '{ALL_THEME_MAP_FILE}' 로드 완료 (총 {data.get('total_stocks', 0)}개 종목 / {len(converted_map)}개 테마)")
        return converted_map
    except Exception as e:
        print(f"⚠️ '{ALL_THEME_MAP_FILE}' 로드 실패 (API 기본 조회로 대체): {e}")
        return None


# ==================================
# API 호출 준비 (헤더/토큰)
# ==================================
def load_token():
    try:
        with open(TOKEN_FILE, 'r') as f:
            token_data = json.load(f); now = datetime.now()
            expires_at_str = token_data.get('expires_at'); access_token = token_data.get('access_token')
            if not access_token: return None
            if expires_at_str:
                try:
                    expires_at = datetime.fromisoformat(expires_at_str)
                    if now < (expires_at - timedelta(minutes=5)): return access_token
                    else: print("🚨 저장된 토큰 만료 또는 만료 임박."); return None
                except ValueError: print(f"🚨 토큰 파일 'expires_at' 형식({expires_at_str}) 오류."); return None
            else: print("⚠️ 토큰 만료 시간 정보 없음. 일단 로드 시도."); return access_token
    except FileNotFoundError: print(f"🚨 '{TOKEN_FILE}' 없음. login.py 실행 필요."); return None
    except json.JSONDecodeError: print(f"🚨 '{TOKEN_FILE}' 형식 오류 (JSON 필요). login.py 재실행 필요."); return None
    except Exception as e: print(f"🚨 토큰 로드 오류: {e}"); traceback.print_exc(); return None

def get_api_headers(retry_login=True):
    token = load_token()
    if not token and retry_login:
        print("                ... 토큰 없거나 만료. login.py 실행 시도 ...")
        try:
            login_module = importlib.import_module("login"); login_module.main()
            token = load_token()
            if not token: raise Exception("login.py 실행 후에도 토큰 로드 실패.")
            print(" ... 토큰 재발급 및 로드 성공 ...")
        except ImportError: raise Exception("login.py 찾을 수 없거나 main 함수 없음.")
        except Exception as e: raise Exception(f"토큰 자동 재발급 실패: {e}")
    if not token: raise Exception("최종 토큰 로드 실패.")
    return {
        "Content-Type": "application/json; charset=utf-8", "Authorization": f"Bearer {token}",
        "appkey": app_key, "appsecret": app_secret, "api-id": None, "custtype": "P",
        "cont-yn": "N", 
        "next-key": "" 
    }


# ==================================
# [1단계] "전체 테마 지도" 생성 (ka90001*2 + ka90002)
# ==================================
def map_theme_stocks(headers):
    print("\n--- [1단계] '전체 테마 지도' 생성 (1회 실행) ---")
    theme_stocks = {}
    
    def fetch_theme_list_by_type(flu_type):
        all_themes_part = []
        cont_yn = 'N'
        next_key = ''
        page_count = 0
        params_ka90001 = { 
            "qry_tp": "0", "stk_cd": "", "date_tp": "1", 
            "thema_nm": "", "flu_pl_amt_tp": flu_type, "stex_tp": "3"
        }
        print(f"                - ka90001 호출 (Type={flu_type}, 연속 조회 시작)...")
        while True: 
            page_count += 1
            local_headers = headers.copy()
            local_headers["api-id"] = "ka90001"
            local_headers["cont-yn"] = cont_yn 
            local_headers["next-key"] = next_key 
            url = f"{host_url}/api/dostk/thme"
            try:
                res = requests.post(url, headers=local_headers, json=params_ka90001, timeout=10)
                res.raise_for_status()
                cont_yn = res.headers.get('cont-yn', 'N')
                next_key = res.headers.get('next-key', '')
                res_data = res.json()
                rt_cd_val = str(res_data.get('rt_cd', res_data.get('return_code', '')))
                if rt_cd_val == '0' and res_data.get('thema_grp'):
                    page_themes = []
                    for theme_info in res_data['thema_grp']:
                        theme_code = theme_info.get('thema_grp_cd')
                        theme_name = theme_info.get('thema_nm')
                        if theme_code and theme_name:
                            cleaned_name = ' '.join(theme_name.split())
                            page_themes.append((theme_code, cleaned_name))
                    all_themes_part.extend(page_themes)
                    if cont_yn != 'Y':
                        break 
                    time.sleep(0.1)
                else:
                    break 
            except Exception:
                break
        return all_themes_part

    themes_type_1 = fetch_theme_list_by_type("1")
    themes_type_3 = fetch_theme_list_by_type("3")
    all_themes_tuples = list(set(themes_type_1 + themes_type_3))
    all_themes = [{'code': code, 'name': name} for code, name in all_themes_tuples]

    local_headers = headers.copy() 
    local_headers["api-id"] = "ka90002"
    url = f"{host_url}/api/dostk/thme"
    total_themes = len(all_themes)
    if total_themes == 0: 
        print("🚨 ka90001에서 가져온 테마 목록이 없습니다."); return None
        
    for i, theme in enumerate(all_themes):
        theme_code = theme['code']; theme_name = theme['name']
        params_ka90002 = { "date_tp": "1", "thema_grp_cd": theme_code, "stex_tp": "3" }
        try:
            res = requests.post(url, headers=local_headers, json=params_ka90002, timeout=10)
            res.raise_for_status(); res_data = res.json()
            rt_cd_val_ka90002 = str(res_data.get('rt_cd', res_data.get('return_code', '')))
            if rt_cd_val_ka90002 == '0' and 'thema_comp_stk' in res_data:
                raw_codes = [s.get('stk_cd') for s in res_data.get('thema_comp_stk', []) if s.get('stk_cd')]
                cleaned_codes = [re.sub(r'\D', '', code)[:6] for code in raw_codes if code and len(re.sub(r'\D', '', code)) >= 6]
                if cleaned_codes: 
                    theme_stocks[theme_name] = list(set(cleaned_codes)) 
            time.sleep(0.15) 
        except Exception: 
            time.sleep(0.15) 

    if not theme_stocks: 
        print("🚨 최종 결과: 매핑된 테마-종목 정보 없음."); return None
    print(f"✅ [1단계] 테마-종목 매핑 완료 ({len(theme_stocks)}개 테마 정보 생성)")
    return theme_stocks


# ==================================
# [1.8단계] 지수 데이터 조회 (ka20006, 날짜 내림차순 정렬로 전일 종가 오차 원천 차단)
# ==================================
def get_index_data(headers):
    index_ids_to_query = [("KOSPI", "001"), ("KOSDAQ", "101")]
    index_results = {
        "KOSPI": {"value": "N/A", "change": "N/A", "rate": "N/A", "raw_value": 0.0},
        "KOSDAQ": {"value": "N/A", "change": "N/A", "rate": "N/A", "raw_value": 0.0}
    }
    
    local_headers = headers.copy()
    local_headers["api-id"] = "ka20006"
    url = f"{host_url}/api/dostk/chart"
    base_dt_str = datetime.now().strftime("%Y%m%d")

    for name, index_code in index_ids_to_query:
        for stex_code in ["1", "3"]:
            params = {"inds_cd": index_code, "base_dt": base_dt_str, "stex_tp": stex_code}
            try:
                time.sleep(0.25)
                res = requests.post(url, headers=local_headers, json=params, timeout=5)
                res.raise_for_status()
                res_data = res.json()
                rt_cd_val = str(res_data.get('rt_cd', res_data.get('return_code', '')))
                
                qry_list = res_data.get('inds_dt_pole_qry', [])
                if rt_cd_val == '0' and len(qry_list) >= 2:
                    sorted_qry = sorted(qry_list, key=lambda x: str(x.get('dt', '')), reverse=True)
                    today_data = sorted_qry[0]
                    today_dt = str(today_data.get('dt', ''))

                    yesterday_data = None
                    for row in sorted_qry[1:]:
                        if str(row.get('dt', '')) != today_dt:
                            yesterday_data = row
                            break
                    if yesterday_data is None:
                        yesterday_data = sorted_qry[1]

                    value_str = str(today_data.get('cur_prc', '0')).replace(',', '').strip()
                    prev_close_str = str(yesterday_data.get('cur_prc', '0')).replace(',', '').strip()
                    if not value_str or not prev_close_str:
                        continue

                    value_val = abs(float(value_str)) / 100.0
                    prev_close_val = abs(float(prev_close_str)) / 100.0
                    if value_val == 0 or prev_close_val == 0:
                        continue

                    change_val = value_val - prev_close_val
                    rate_val = (change_val / prev_close_val) * 100.0
                    index_results[name] = {
                        "value": f"{value_val:,.2f}",
                        "change": f"{change_val:+,.2f}",
                        "rate": f"{rate_val:+,.2f}%",
                        "raw_value": value_val
                    }
                    print(f"         - [지수] {name}: {value_val:,.2f} ({change_val:+,.2f} / {rate_val:+,.2f}%) [기준일:{today_dt} vs 전일:{yesterday_data.get('dt','')}]")
                    break
            except Exception:
                time.sleep(0.3)
    return index_results


# ==================================
# [1.85단계] 시장 전체 수급 조회 (ka10051)
# ==================================
def get_market_supply(headers):
    market_ids_to_query = [("KOSPI", "0"), ("KOSDAQ", "1")]
    supply_results = {
        "KOSPI": {"ind": 0, "for": 0, "inst": 0},
        "KOSDAQ": {"ind": 0, "for": 0, "inst": 0}
    }

    local_headers = headers.copy()
    local_headers["api-id"] = "ka10051"
    url = f"{host_url}/api/dostk/sect"
    base_dt_str = datetime.now().strftime("%Y%m%d")

    def parse_supply_value(value_str):
        if not value_str: return 0
        cleaned_str = value_str.strip().replace(',', '')
        if cleaned_str == '0' or not cleaned_str: return 0
        try:
            val = int(cleaned_str.lstrip('+-'))
            if cleaned_str.startswith('-'): val *= -1
            return val
        except ValueError:
            return 0

    for name, market_code in market_ids_to_query:
        params = {"mrkt_tp": market_code, "amt_qty_tp": "0", "base_dt": base_dt_str, "stex_tp": "3"}
        try:
            res = requests.post(url, headers=local_headers, json=params, timeout=5)
            res.raise_for_status()
            res_data = res.json()
            rt_cd_val = str(res_data.get('rt_cd', res_data.get('return_code', '')))
            supply_list = res_data.get('inds_netprps')
            if rt_cd_val == '0' and supply_list:
                total_market_data = supply_list[0]
                supply_results[name] = {
                    "ind": parse_supply_value(total_market_data.get('ind_netprps', '0')),
                    "for": parse_supply_value(total_market_data.get('frgnr_netprps', '0')),
                    "inst": parse_supply_value(total_market_data.get('orgn_netprps', '0'))
                }
            time.sleep(0.1)
        except Exception:
            time.sleep(0.1)
    return supply_results


# ==================================
# [1.9단계] 네이버 실시간 뉴스 조회
# ==================================
def get_breaking_news():
    if not naver_client_id or not naver_client_secret:
        return []
    naver_headers = {
        "X-Naver-Client-Id": naver_client_id,
        "X-Naver-Client-Secret": naver_client_secret,
    }
    params = {"query": "증시 특징주 | 증시 속보", "display": 10, "sort": "date"}
    url = "https://openapi.naver.com/v1/search/news.json"
    news_list = []
    try:
        res = requests.get(url, headers=naver_headers, params=params, timeout=5)
        res.raise_for_status()
        res_data = res.json()
        if res_data.get('items'):
            for item in res_data['items']:
                title_cleaned = re.sub(r'<[^>]+>', '', item.get('title', 'N/A'))
                news_list.append({"title": title_cleaned, "link": item.get('link', '#')})
    except Exception:
        pass
    return news_list


# ==================================
# [2단계] 거래대금 상위 필터링 (ka10032, Top 100 + 300억, 장마감 폴백 지원)
# ==================================
def get_filtered_stock_cache(headers):
    min_value_million = current_min_value_million()
    print(f"\n--- [2단계] 거래대금 상위 필터링 시작 (ka10032, 하한 {min_value_million // 100}억) ---")
    stock_data_cache_raw = {}
    
    local_headers = headers.copy()
    local_headers["api-id"] = "ka10032"
    url = f"{host_url}/api/dostk/rkinfo"
    market_types_to_query = ["001", "101"] 
    FILTER_KEYWORDS = [
        "스팩", "ETN", "KODEX", "TIGER", "ARIRANG", "HANARO", "KOSEF", 
        "SOL", "RISE", "PLUS", " K ", "ACE",
        "액티브", "TIMEFOLIO", "KoAct", "KIWOOM"
    ]
    
    for mrkt_tp in market_types_to_query:
        market_name = "KOSPI" if mrkt_tp == "001" else "KOSDAQ"
        market_loaded = False
        for stex_code in ["1", "3"]:
            params = {
                "mrkt_tp": mrkt_tp,   
                "mang_stk_incls": "0",
                "stex_tp": stex_code      
            }
            try:
                res = requests.post(url, headers=local_headers, json=params, timeout=10)
                res.raise_for_status(); res_data = res.json()
                rt_cd_val = str(res_data.get('rt_cd', res_data.get('return_code', '')))
                if rt_cd_val == '0' and res_data.get('trde_prica_upper'):
                    stock_list = res_data['trde_prica_upper']
                    print(f"         - [ka10032] {market_name}(stex={stex_code}) 상위 {len(stock_list)}개 종목 확인.")
                    filtered_count = 0
                    for stock_info in stock_list:
                        raw_code = stock_info.get('stk_cd'); name = stock_info.get('stk_nm')
                        value_str_million = stock_info.get('trde_prica', '0') 
                        if not raw_code or not name: continue
                        code = re.sub(r'\D', '', raw_code)[:6] 
                        if len(code) != 6: continue
                        
                        name_with_spaces = f" {name} "
                        if name.endswith("우") or any(keyword in name_with_spaces for keyword in FILTER_KEYWORDS):
                            filtered_count += 1
                            continue
                            
                        value_val_million_int = int(value_str_million) if value_str_million.lstrip('-').isdigit() else 0
                        value_val_won = value_val_million_int * 1_000_000
                        if value_val_million_int < min_value_million:
                            continue
                        if code not in stock_data_cache_raw or value_val_won > stock_data_cache_raw[code]['value']:
                            stock_data_cache_raw[code] = {'code': code, 'name': name, 'value': value_val_won}
                        market_loaded = True
                    if filtered_count > 0:
                        print(f"         - [Filter] {market_name}에서 '관리/스팩/우선주/ETF' {filtered_count}개 제외.")
                    if market_loaded:
                        break
                else:
                    print(f"         [API 응답] ka10032 ({market_name}, stex={stex_code}) (rt_cd:{rt_cd_val}) Msg: {res_data.get('msg1', 'N/A')}")
                time.sleep(0.15) 
            except requests.exceptions.Timeout:
                print(f"         [에러] ka10032 ({market_name}) 조회 시간 초과."); time.sleep(0.1)
            except Exception as e:
                print(f"         [에러] ka10032 ({market_name}) 조회 예외: {e}"); time.sleep(0.1)
            
    if not stock_data_cache_raw: 
        print("         🚨 ka10032 API에서 유효한 종목 데이터를 가져오지 못했습니다. (캐시 비어있음)")
        return None
    print(f"         - ✅ 총 {len(stock_data_cache_raw)}개 종목 실시간 데이터 캐시 완료. (ETF/거래대금 하한 미만 등 제외)")

    all_stocks_sorted = sorted(stock_data_cache_raw.values(), key=lambda x: x['value'], reverse=True)
    top_100_stocks = all_stocks_sorted[:100]
    final_stock_cache = {stock['code']: stock for stock in top_100_stocks}
    print(f"\n✅ [2단계] 필터링 완료: (ka10032 {len(stock_data_cache_raw)}개 -> Top 100: {len(final_stock_cache)}개 종목)")
    return final_stock_cache


# ==================================
# [3단계 Helper] 데이터 집계 헬퍼 함수
# ==================================
def process_category_from_cache(codes_list, category_name, stock_data_cache, is_large_cap=False):
    print(f"         - [HELPER] [{category_name}] 처리 중... (대상 종목: {len(codes_list)}개, *캐시 조회*)")
    if not codes_list:
        return None
    
    MIN_VALUE_10B = 10_000_000_000
    stock_dict = {} 

    for code in codes_list:
        if code and len(code) == 6:
            cleaned_code = re.sub(r'\D', '', code)[:6]
            if len(cleaned_code) == 6:
                data = stock_data_cache.get(cleaned_code) 
                if data: 
                    stock_dict[cleaned_code] = data 
    
    if not stock_dict: 
        return None

    top_n = 10
    key_name = 'top_10_info'
    if is_large_cap:
        if category_name in ["KOSPI 100", "KOSDAQ 50"]:
            top_n = 5
            key_name = 'top_5_info'
        elif category_name == "반도체 대형주":
            top_n = 20
            key_name = 'top_20_info' 

    filtered_stocks_for_topN = [s for s in stock_dict.values() if s['value'] >= MIN_VALUE_10B]
    stock_list_sorted = sorted(filtered_stocks_for_topN, key=lambda x: x['value'], reverse=True)
    top_n_list = stock_list_sorted[:top_n]; top_info_formatted = []
    
    for info in top_n_list:
        value_억 = math.floor(info['value'] / 100_000_000)
        top_info_formatted.append({'code': info['code'], 'name': info['name'], 'value_억': value_억})

    total_value_won = sum(info['value'] for info in stock_dict.values() if info['value'] > 0)
    total_value_억 = round(total_value_won / 100_000_000)

    if total_value_억 > 0:
        result_data = {key_name: top_info_formatted, 'total_value_억': total_value_억}
        return result_data
    return None


# ==================================
# [3단계] "거래대금 상위" 기준 + "테마 누락" 종목 자동 분류
# ==================================
def get_theme_data(kiwoom_theme_map, stock_data_cache, kospi_100_codes, kosdaq_50_codes):
    print("\n--- [3단계] 테마 그룹화 및 종목 매칭 시작 (V5: 대형주 중복 집계) ---")
    category_results = {}
    MIN_VALUE_10B = 10_000_000_000
    
    result_semi_large = process_category_from_cache(
        list(SEMICON_LARGE_CAP_CODES), "반도체 대형주", stock_data_cache, is_large_cap=True
    )
    if result_semi_large: category_results["반도체 대형주"] = result_semi_large

    if KOSPI_100_FILTERED:
        result_k100 = process_category_from_cache(
            list(KOSPI_100_FILTERED), "KOSPI 100", stock_data_cache, is_large_cap=True
        )
        if result_k100: category_results["KOSPI 100"] = result_k100

    if kosdaq_50_codes:
        result_q50 = process_category_from_cache(
            list(kosdaq_50_codes), "KOSDAQ 50", stock_data_cache, is_large_cap=True
        )
        if result_q50: category_results["KOSDAQ 50"] = result_q50

    stock_to_themes_lookup = {} 
    for theme_name, stock_codes_list in kiwoom_theme_map.items():
        for stock_code in stock_codes_list:
            if stock_code in SEMICON_LARGE_CAP_CODES: continue 
            if stock_code not in stock_to_themes_lookup:
                stock_to_themes_lookup[stock_code] = []
            stock_to_themes_lookup[stock_code].append(theme_name)

    theme_to_stock_data_overlap = {}
    stock_to_themes_map = {} 
    large_cap_codes_processed = SEMICON_LARGE_CAP_CODES

    for stock_code, stock_data in stock_data_cache.items():
        if stock_code in large_cap_codes_processed:
            continue
            
        themes_for_this_stock = MANUAL_THEME_MAP.get(stock_code)
        if not themes_for_this_stock:
            themes_for_this_stock = stock_to_themes_lookup.get(stock_code)
        if not themes_for_this_stock:
            if stock_code not in KOSPI_100_FILTERED and stock_code not in KOSDAQ_50_CODES:
                if stock_data.get('value', 0) >= MIN_VALUE_10B:
                    themes_for_this_stock = ['기타 (테마 누락)']
                else:
                    continue
            else:
                continue
        
        stock_to_themes_map[stock_code] = themes_for_this_stock
        for theme_name in themes_for_this_stock:
            if theme_name not in theme_to_stock_data_overlap:
                theme_to_stock_data_overlap[theme_name] = []
            theme_to_stock_data_overlap[theme_name].append(stock_data)

    theme_totals_with_overlap = {}
    for api_theme_name, stock_list in theme_to_stock_data_overlap.items():
        total_value_won = sum(info['value'] for info in stock_list if info['value'] > 0)
        theme_totals_with_overlap[api_theme_name] = total_value_won

    stock_to_best_theme = {} 
    for stock_code, themes in stock_to_themes_map.items():
        if not themes:
            continue
        if len(themes) == 1:
            stock_to_best_theme[stock_code] = themes[0]
            continue
        best_theme = ""
        max_value = -1
        for theme_name in themes:
            theme_total_value = theme_totals_with_overlap.get(theme_name, 0)
            if theme_total_value > max_value:
                max_value = theme_total_value
                best_theme = theme_name
        if best_theme:
            stock_to_best_theme[stock_code] = best_theme

    theme_to_stock_data_final = {}
    for stock_code, best_theme_name in stock_to_best_theme.items():
        if best_theme_name not in theme_to_stock_data_final:
            theme_to_stock_data_final[best_theme_name] = []
        stock_data = stock_data_cache.get(stock_code)
        if stock_data:
            theme_to_stock_data_final[best_theme_name].append(stock_data)

    for api_theme_name, stock_list in theme_to_stock_data_final.items():
        total_value_won = sum(info['value'] for info in stock_list if info['value'] > 0)
        total_value_억 = round(total_value_won / 100_000_000)
        if total_value_억 <= 0:
            continue 

        filtered_stocks_for_topN = [s for s in stock_list if s['value'] >= MIN_VALUE_10B]
        stock_list_sorted = sorted(filtered_stocks_for_topN, key=lambda x: x['value'], reverse=True)
        top_n_list = stock_list_sorted[:10]; top_info_formatted = []
        
        for info in top_n_list:
            value_억 = math.floor(info['value'] / 100_000_000)
            top_info_formatted.append({
                'code': info['code'], 
                'name': info['name'], 
                'value_억': value_억
            })
        
        category_results[api_theme_name] = {
            'top_10_info': top_info_formatted,
            'total_value_억': total_value_억
        }
    
    print(f"\n✅ [3단계] 테마 집계 완료. (총 {len(category_results)}개 카테고리)")
    return category_results


# ==================================
# [4단계] 수급 집계 (ka10064)
# ==================================
def get_supply_for_top_5(category_results, headers):
    print("\n--- [4단계] Top N 종목 장중 수급 집계 (ka10064) ---")
    local_headers = headers.copy()
    local_headers["api-id"] = "ka10064"
    url = f"{host_url}/api/dostk/chart"
    category_supply_agg = {}
    MIN_VALUE_30B_OK = 300

    def parse_supply_string(value_str):
        if not value_str:
            return 0
        cleaned_str = value_str.strip().replace(',', '')
        if cleaned_str == '0' or not cleaned_str:
            return 0
        try:
            val = int(cleaned_str.lstrip('+-'))
            if cleaned_str.startswith('-'):
                val *= -1
            return val
        except ValueError:
            return 0

    for category, data in category_results.items():
        top_n_key = 'top_10_info' 
        if category == "반도체 대형주":
            top_n_key = 'top_20_info'
        elif category in ["KOSPI 100", "KOSDAQ 50"]:
            top_n_key = 'top_5_info'

        top_n_info_list = data.get(top_n_key, []) if data else []
        if category not in ["반도체 대형주", "KOSPI 100", "KOSDAQ 50"]:
            top_n_info_list_sliced = top_n_info_list[:5]
        else:
            top_n_info_list_sliced = top_n_info_list

        final_info_list = [
            info for info in top_n_info_list_sliced 
            if info.get('value_억', 0) >= MIN_VALUE_30B_OK
        ]
        
        stock_list = [info['code'] for info in final_info_list]
        if not stock_list: 
            category_supply_agg[category] = {'inst': 0, 'foreign': 0}
            continue

        total_category_inst_supply = 0
        total_category_foreign_supply = 0
        
        for stock_code in stock_list:
            params = { 
                "mrkt_tp": "000",
                "amt_qty_tp": "1",
                "trde_tp": "0",
                "stk_cd": stock_code
            }
            try:
                res = requests.post(url, headers=local_headers, json=params, timeout=10)
                res.raise_for_status(); res_data = res.json()
                rt_cd_val = str(res_data.get('rt_cd', res_data.get('return_code', '')))
                supply_list = res_data.get('opmr_invsr_trde_chart')
                if rt_cd_val == '0' and supply_list:
                    latest_supply_data = supply_list[-1]
                    inst_supply = parse_supply_string(latest_supply_data.get('orgn', '0'))
                    foreign_supply = parse_supply_string(latest_supply_data.get('frgnr_invsr', '0'))
                    total_category_inst_supply += inst_supply
                    total_category_foreign_supply += foreign_supply
            except Exception:
                pass
            time.sleep(0.1) 
            
        inst_supply_mil = round(total_category_inst_supply)
        foreign_supply_mil = round(total_category_foreign_supply)
        category_supply_agg[category] = {'inst': inst_supply_mil, 'foreign': foreign_supply_mil}
            
    return category_supply_agg


# ==================================
# [4.5단계] 카테고리 이름 변경 헬퍼
# ==================================
def get_category_rename_map():
    return {
        "반도체 대형주": "삼전+닉스",
        "KOSPI 100": "KOSPI 100 - TOP 5", 
        "KOSDAQ 50": "KOSDAQ 50 - TOP 5",
        "2차전지_소재(양극화물질등)": "2차전지(소재)",
        "2차전지_완제품": "2차전지(완제품)",
        "그린카_하이브리드카/전기차": "자동차/부품",
        "로봇_지능형": "로봇",
        "원자력_기자재": "원자력",
        "SNS(Social Network Service)": "엔터/플랫폼",
        "온실가스배출저감": "수소(친환경)",
        "U-헬스케어": "의료AI/U-헬스",
        "반도체_전공정장비": "반도체(전공정)",
        "반도체_후공정": "반도체(후공정)",
        "휴대폰_카메라": "IT(카메라)",
        "SI(시스템통합)": "IT(SI)",
        "AMOLED_소재": "IT(AMOLED소재)",
        "AMOLED_장비": "IT(AMOLED장비)",
        "PCB(인쇄회로기판)": "IT(PCB)",
        "바이오_바이오시밀러/베터": "바이오(시밀러)",
        "신약개발/기술수출": "바이오(신약)",
        "바이오_진단/백신": "바이오(진단)",
        "조선_Eco선": "조선",
        "조선_해양플랜트": "조선(해양)",
    }

def rename_categories(data_dict, rename_map):
    renamed_dict = {}
    if not data_dict:
        return {}
    for key, value in data_dict.items():
        new_key = rename_map.get(key, key)
        renamed_dict[new_key] = value
    return renamed_dict


# ==================================
# 5단계 헬퍼: 수급/지수 추이 차트 생성
# ==================================
def create_supply_trend_chart(trend_data, title_name):
    if not trend_data:
        return f'<div class="chart-placeholder">실시간 {title_name} 수급/지수 데이터가 없습니다.</div>'
    
    try:
        df = pd.DataFrame(trend_data)
        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=df['time'], y=df['ind'], name='개인',
            line=dict(color='orange', width=2),
            hovertemplate='개인: %{y:+,d} (백만)<extra></extra>'
        ))
        fig.add_trace(go.Scatter(
            x=df['time'], y=df['for'], name='외국인',
            line=dict(color='blue', width=2),
            hovertemplate='외국인: %{y:+,d} (백만)<extra></extra>'
        ))
        fig.add_trace(go.Scatter(
            x=df['time'], y=df['inst'], name='기관',
            line=dict(color='green', width=2),
            hovertemplate='기관: %{y:+,d} (백만)<extra></extra>'
        ))
        fig.add_trace(go.Scatter(
            x=df['time'], y=df['index'], name='지수',
            line=dict(color='black', width=3),
            yaxis='y2',
            hovertemplate='지수: %{y:,.2f}<extra></extra>'
        ))

        fig.update_layout(
            margin=dict(t=25, l=10, r=10, b=10), 
            paper_bgcolor='#ffffff',
            plot_bgcolor='#f8f9fa',
            legend=dict(
                orientation="h",
                yanchor="bottom", y=1.02,
                xanchor="right", x=1,
                font=dict(size=10)
            ),
            xaxis=dict(
                showgrid=False,
                showline=True,
                linecolor='#ccc',
                tickfont=dict(size=9),
                title_text=None
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor='#e0e0e0',
                zerolinecolor='#a0a0a0',
                zerolinewidth=1,
                showticklabels=False,
                title_text=None
            ),
            yaxis2=dict(
                overlaying='y',
                side='right',
                showgrid=False,
                showticklabels=False,
                title_text=None
            ),
            hovermode="x unified"
        )
        return fig.to_html(include_plotlyjs='cdn', full_html=False, config={'displayModeBar': False})

    except Exception as e:
        print(f"🚨 {title_name} 차트 생성 오류: {e}")
        return f'<div class="chart-placeholder">{title_name} 차트 생성 중 오류가 발생했습니다.</div>'


# ==================================
# [5단계] 시각화 HTML
# ==================================
def visualize_treemap(category_results, supply_data, index_data, news_data, supply_trend_data, current_dt_str, is_market_closed=False, next_open_time=None, leader_popup_html=""):
    html_filename = HTML_FILENAME_IN_REPO
    page_title = f"실시간 테마 수급 현황 ({current_dt_str})" 

    if is_market_closed and next_open_time:
        print("\n--- [5단계] 장 마감 정보 HTML 생성 (실시간 업데이트 포함) ---")
        now = datetime.now(); next_open_iso = next_open_time.isoformat()
        html_content = f"""<html><head><meta charset="utf-8" /><title>{page_title} - 장 마감</title><style>body {{ font-family: sans-serif, Arial, Helvetica; display: flex; align-items: center; justify-content: center; min-height: 100vh; background-color: #333; color: #f0f0f0; text-align: center; margin: 0; padding: 0; }}.container {{ background-color: #444; padding: 40px; border-radius: 10px; box-shadow: 0 4px 15px rgba(0,0,0,0.4); }} h1 {{ margin-top: 0; color: #76c7c0; }} p {{ font-size: 1.2em; }} #current-time {{ font-size: 1.1em; color: #ccc; }} #countdown {{ font-size: 1.8em; font-weight: bold; color: #f9a825; margin-top: 15px; }} </style></head><body><div class="container"><h1>실시간 테마 수급 현황</h1><p>현재 시장 운영 시간이 아닙니다.</p><p id="current-time">현재 시간: {now.strftime('%Y-%m-%d %H:%M:%S')}</p><hr style="border-color: #555;"><p>다음 개장 시간:<br><strong>{next_open_time.strftime('%Y-%m-%d %H:%M:%S')}</strong></p><div id="countdown"></div></div><script>const nextOpenTime = new Date("{next_open_iso}"); function updateTimers() {{ const now = new Date(); const y = now.getFullYear(); const m = String(now.getMonth() + 1).padStart(2, '0'); const d = String(now.getDate()).padStart(2, '0'); const h = String(now.getHours()).padStart(2, '0'); const min = String(now.getMinutes()).padStart(2, '0'); const s = String(now.getSeconds()).padStart(2, '0'); document.getElementById('current-time').innerText = `현재 시간: ${{y}}-${{m}}-${{d}} ${{h}}:${{min}}:${{s}}`; const diff = nextOpenTime.getTime() - now.getTime(); if (diff <= 0) {{ document.getElementById('countdown').innerHTML = "곧 장이 시작됩니다! (페이지 새로고침)"; setTimeout(() => window.location.reload(), 1000); return; }} const days = Math.floor(diff / (1000 * 60 * 60 * 24)); const hours = Math.floor((diff % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60)); const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60)); const seconds = Math.floor((diff % (1000 * 60)) / 1000); let countdownText = "개장까지 "; if (days > 0) countdownText += `${{days}}일 `; countdownText += `${{String(hours).padStart(2, '0')}}:${{String(minutes).padStart(2, '0')}}:${{String(seconds).padStart(2, '0')}}`; document.getElementById('countdown').innerHTML = countdownText; }} setInterval(updateTimers, 1000); updateTimers(); </script></body></html>"""
        try:
            with open(html_filename, 'w', encoding='utf-8') as f: f.write(html_content)
            print(f"✅ '{html_filename}' 파일에 장 마감 정보 저장 완료.")
            return True
        except Exception as e: print(f"🚨 장 마감 HTML 파일 저장 오류: {e}"); return False
    
    else: 
        print("\n--- [5단계] HTML 레이아웃 생성 (장중/장마감 데이터 반영) ---")
        try:
            parts = current_dt_str.split(' ')
            date_str = parts[0]
            time_only_str = parts[1]
        except Exception:
            date_str = current_dt_str
            time_only_str = "N/A"

        large_cap_categories = ["삼전+닉스", "KOSPI 100 - TOP 5", "KOSDAQ 50 - TOP 5"]
        large_cap_data = {cat: category_results.get(cat) for cat in large_cap_categories}
        theme_data = {k: v for k, v in category_results.items() if k not in large_cap_categories}
        large_cap_valid = any(large_cap_data.get(key) for key in large_cap_data)
        if not large_cap_valid and not theme_data:
            return False

        news_html = '<div class="news-box"><h3>📰 주요 증시 속보 (Naver)</h3><ol>'
        if news_data:
            for news_item in news_data:
                news_html += f'<li><a href="{news_item.get("link", "#")}" target="_blank">{news_item.get("title")}</a></li>'
        else:
            news_html += "<li>실시간 뉴스를 불러오지 못했습니다.</li>"
        news_html += '</ol></div>'

        def format_index_text_box(name, data):
            value = data.get('value', 'N/A'); change = data.get('change', 'N/A'); rate = data.get('rate', 'N/A')
            color_class = "idx-neutral"
            if rate != "N/A" and rate.startswith('+') and rate != "+0.00%":
                color_class = "idx-red"
            elif rate != "N/A" and rate.startswith('-'):
                color_class = "idx-blue"
            change_text = f"{change} ({rate})" if change != "N/A" and rate != "N/A" else "N/A"
            return f"""<div class="index-text-box {color_class}"><span class="idx-name">{name}</span><span class="idx-value">{value}</span><span class="idx-change">{change_text}</span></div>"""
        
        kospi_text_html = format_index_text_box("KOSPI", index_data.get("KOSPI", {}))
        kosdaq_text_html = format_index_text_box("KOSDAQ", index_data.get("KOSDAQ", {}))
        kospi_chart_html = create_supply_trend_chart(supply_trend_data.get("KOSPI", []), "KOSPI")
        kosdaq_chart_html = create_supply_trend_chart(supply_trend_data.get("KOSDAQ", []), "KOSDAQ")
        
        left_column_html = ''
        for category_name in large_cap_categories:
            data_dict = large_cap_data.get(category_name)
            total_value = data_dict.get('total_value_억', 0) if data_dict and isinstance(data_dict, dict) else 0
            supply_dict = supply_data.get(category_name, {'inst': 0, 'foreign': 0})
            inst_supply_억 = round(supply_dict.get('inst', 0) / 100)
            foreign_supply_억 = round(supply_dict.get('foreign', 0) / 100)
            left_column_html += f'<div class="large-cap-box"><h3>{category_name}<br>[{total_value:,.0f} / {inst_supply_억:+,.0f} / {foreign_supply_억:+,.0f}]</h3><ol>'
            top_key = 'top_10_info'
            if category_name == "삼전+닉스": top_key = 'top_20_info'
            elif category_name in ["KOSPI 100 - TOP 5", "KOSDAQ 50 - TOP 5"]: top_key = 'top_5_info'
            top_list = data_dict.get(top_key, []) if data_dict and isinstance(data_dict, dict) else []
            if top_list:
                for item in top_list:
                    left_column_html += f'<li>{item.get("name", "N/A")} ({item.get("value_억", 0):,})</li>'
            else:
                left_column_html += "<li>100억 이상 종목 없음</li>"
            left_column_html += '</ol></div>'

        treemap_html_string = ""
        plot_data_list = []
        for category_name, data_dict in theme_data.items(): 
            if not data_dict: continue
            total_value_hm = data_dict.get('total_value_억', 0)
            if total_value_hm > 0:
                top_info_list = data_dict.get('top_10_info', []) 
                top_raw_list = [f"{i+1}. {info.get('name', 'N/A')} ({info.get('value_억', 0):,})" for i, info in enumerate(top_info_list)]
                supply_dict = supply_data.get(category_name, {'inst': 0, 'foreign': 0})
                inst_supply_억 = round(supply_dict.get('inst', 0) / 100)
                foreign_supply_억 = round(supply_dict.get('foreign', 0) / 100)
                plot_data_list.append({
                    '카테고리': category_name, '거래대금합계(억)': total_value_hm, 
                    '기관수급(억)': inst_supply_억, '외국인수급(억)': foreign_supply_억,
                    'Top_Raw_List': top_raw_list
                })
        
        if plot_data_list:
            plot_data_list.sort(key=lambda x: x['거래대금합계(억)'], reverse=True)
            top_10_data = plot_data_list[:10]
            if top_10_data:
                plot_labels=[d['카테고리'] for d in top_10_data]
                plot_values=[d['거래대금합계(억)'] for d in top_10_data]
                plot_inst_supply=[d['기관수급(억)'] for d in top_10_data] 
                plot_foreign_supply = [d['외국인수급(억)'] for d in top_10_data]
                plot_custom_raw=[d['Top_Raw_List'] for d in top_10_data]
                plot_custom_html = ["<br>".join([f"<span style='font-size: 13px;'>{item}</span>" for item in raw_list]) for raw_list in plot_custom_raw]
                df_plot = pd.DataFrame({
                    'label': plot_labels, 'value': plot_values, 
                    'inst_supply': plot_inst_supply, 'foreign_supply': plot_foreign_supply,
                    'raw_list_str': ["<br>".join(lst) for lst in plot_custom_raw], 
                    'html_list_str': plot_custom_html
                })
                fig = go.Figure(go.Treemap(
                    labels=df_plot['label'], parents=[""]*len(df_plot), values=df_plot['value'],
                    customdata=df_plot[['raw_list_str','html_list_str','inst_supply', 'foreign_supply']],
                    textfont={'size': 18},
                    textinfo="label+value",
                    texttemplate="%{label}<br><span style='font-size: 14px;'>[%{value:,.0f} / %{customdata[2]:+,.0f} / %{customdata[3]:+,.0f}]</span><br>%{customdata[1]}",
                    marker_colorscale='Greens', marker_colors=df_plot['value'],
                    hovertemplate="<b>%{label}</b><br>테마 전체 합계: %{value:,.0f}<br>Top 10 기관 순매수: %{customdata[2]:+,.0f}<br>Top 10 외국인 순매수: %{customdata[3]:+,.0f}<br><br><b>Top 10 종목 (거래대금, 100억 이상):</b><br>%{customdata[0]}<extra></extra>"
                ))
                fig.update_layout(margin=dict(t=10,l=10,r=10,b=10), plot_bgcolor='#f8f9fa', hovermode="closest")
                treemap_html_string = fig.to_html(include_plotlyjs='cdn', full_html=False, config={'displayModeBar': False})
            else: 
                treemap_html_string = "<p>거래대금 상위 10개 테마가 없습니다.</p>"
        else: 
            treemap_html_string = "<p>거래대금 0원 초과 테마가 없습니다.</p>"

        all_stocks_list = []
        for category_name, data_dict in theme_data.items():
            if not data_dict: continue
            for stock_info in data_dict.get('top_10_info', []):
                if stock_info.get('value_억', 0) > 0:
                    all_stocks_list.append(stock_info)
        all_stocks_list.sort(key=lambda x: x.get('value_억', 0), reverse=True)
        top_3_stocks = all_stocks_list[:3]
        if top_3_stocks:
            summary_items = [f"<strong>{i+1}. {s.get('name', 'N/A')}</strong> ({s.get('value_억', 0):,.0f}억)" for i, s in enumerate(top_3_stocks)]
            summary_html = f'<div class="summary">💡 금일 거래대금 Top 3: {" / ".join(summary_items)}</div>'
        else:
            summary_html = '<div class="summary">💡 집계된 종목 정보가 없습니다.</div>'

        try:
            full_html = f"""<html><head><meta charset="utf-8" /><meta http-equiv="refresh" content="50"><title>{page_title}</title>
<style>
    html, body {{ height: 100vh; margin: 0; padding: 0; font-family: sans-serif, Arial, Helvetica; background-color: #f8f9fa; overflow: hidden; display: flex; flex-direction: column; }}
    .main-header-bar {{ display: flex; flex-direction: row; align-items: center; justify-content: flex-start; padding: 0 15px; margin-top: 10px; margin-bottom: 5px; flex-shrink: 0; }}
    .main-header-bar h2 {{ margin: 0; color: #333; margin-left: 20px; font-size: 1.5em; }}
    .header-container {{ display: flex; flex-direction: row; flex-shrink: 0; padding: 0 15px 10px 15px; gap: 15px; height: 180px; min-height: 180px; }}
    .news-box-wrapper {{ width: 30%; min-width: 250px; flex-shrink: 0; box-sizing: border-box; height: 100%; }}
    .charts-area-wrapper {{ flex-grow: 1; box-sizing: border-box; height: 100%; display: flex; flex-direction: row; gap: 8px; min-width: 0; }}
    .index-chart-group {{ display: flex; flex-direction: row; flex-grow: 1; flex-basis: 0; height: 100%; min-width: 0; gap: 8px; }}
    .index-text-box {{ flex-basis: 150px; min-width: 130px; flex-shrink: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 10px; background-color: #ffffff; border: 1px solid #dee2e6; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); box-sizing: border-box; height: 100%; }}
    .idx-name {{ font-size: 16px; font-weight: 600; color: #555; }}
    .idx-value {{ font-size: 22px; font-weight: bold; margin-top: 5px; }}
    .idx-change {{ font-size: 15px; margin-top: 3px; }}
    .idx-red .idx-value, .idx-red .idx-change {{ color: #d94545; }}
    .idx-blue .idx-value, .idx-blue .idx-change {{ color: #3b82f6; }}
    .idx-neutral .idx-value {{ color: #333; }}
    .idx-neutral .idx-change {{ color: #888; }}
    .chart-container {{ flex-grow: 1; flex-shrink: 1; min-width: 100px; height: 100%; background-color: #ffffff; border: 1px solid #dee2e6; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); padding: 0px; box-sizing: border-box; }}
    .chart-container .plotly-graph-div, .chart-container .js-plotly-plot {{ height: 100% !important; width: 100% !important; }}
    .chart-placeholder {{ width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; color: #aaa; font-size: 14px; background-color: #fcfcfc; }}
    .news-box {{ border: 1px solid #dee2e6; padding: 12px; border-radius: 8px; background-color: #fdf8e3; box-shadow: 0 1px 3px rgba(0,0,0,0.1); height: 100%; box-sizing: border-box; overflow-y: auto; }}
    .news-box h3 {{ margin-top: 0; margin-bottom: 8px; color: #7a5f03; font-size: 1.05em; font-weight: 600; }}
    .news-box ol {{ margin: 0; padding-left: 18px; font-size: 13px; color: #212529; list-style-position: inside; }}
    .news-box li {{ margin-bottom: 5px; line-height: 1.4; }}
    .news-box a {{ text-decoration: none; color: #333; }}
    .news-box a:hover {{ text-decoration: underline; color: #000; }}
    .container {{ display: flex; flex-grow: 1; padding: 0 15px 15px 15px; box-sizing: border-box; overflow: hidden; min-height: 0; margin-top: 10px; }}
    .left-column {{ width: 30%; min-width: 250px; padding-right: 15px; box-sizing: border-box; overflow-y: auto; height: 100%; }}
    .right-column {{ width: 70%; flex-grow: 1; height: 100%; display: flex; flex-direction: column; min-width: 0; overflow-y: auto; }}
    .right-content {{ display: flex; flex-direction: column; box-sizing: border-box; }}
    .right-content .plotly-graph-div {{ flex-grow: 1; min-height: 500px; width: 100%; }}
    .right-content .plotly-graph-div .js-plotly-plot, .right-content .plotly-graph-div .main-svg {{ height: 100% !important; width: 100% !important; }}
    .large-cap-box {{ border: 1px solid #dee2e6; margin-bottom: 15px; padding: 12px; border-radius: 8px; background-color: #e9f5e9; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
    .large-cap-box h3 {{ margin-top: 0; margin-bottom: 8px; color: #1a5e20; font-size: 1.05em; font-weight: 600; }}
    .large-cap-box ol {{ margin: 0; padding-left: 18px; font-size: 13px; color: #212529; list-style-position: inside; }}
    .large-cap-box li {{ margin-bottom: 4px; line-height: 1.4; }}
    .summary {{ text-align: center; margin: 10px 0 0 0; font-size: 1.1em; color: #495057; background-color: #e9ecef; padding: 10px; border-radius: 5px; flex-shrink: 0; box-sizing: border-box; height: auto; }}
    .treemap-title {{ text-align: center; font-size: 16px; font-weight: 600; color: #555; background-color: #e9ecef; padding: 10px; border-radius: 5px; margin-bottom: 10px; flex-shrink: 0; height: auto; box-sizing: border-box; }}
</style></head>
<body>
    <div class="main-header-bar">{leader_popup_html}<h2>[{date_str}] 장중 테마 수급 현황({time_only_str} 기준)</h2><a href="postit_widget.html" target="_blank" style="margin-left:auto;background:#f9a825;color:#333;font-weight:700;text-decoration:none;padding:8px 16px;border-radius:8px;font-size:15px;box-shadow:0 1px 3px rgba(0,0,0,0.15);">📌 포스트잇 열기</a></div>
    <div class="header-container">
        <div class="news-box-wrapper">{news_html}</div>
        <div class="charts-area-wrapper">
            <div class="index-chart-group">{kospi_text_html}<div class="chart-container">{kospi_chart_html}</div></div>
            <div class="index-chart-group">{kosdaq_text_html}<div class="chart-container">{kosdaq_chart_html}</div></div>
        </div>
    </div>
    <div class="container">
        <div class="left-column">{left_column_html}</div>
        <div class="right-column">
            <div class="right-content">
                <div class="treemap-title">수급 테마 Top 10 [총 거래대금 / 기관 순매수 / 외국인 순매수]</div>
                <div class="plotly-graph-div">{treemap_html_string}</div>
                {summary_html}
            </div>
        </div>
    </div>
    <script>(function() {{ setTimeout(() => {{ window.dispatchEvent(new Event('resize')); }}, 200); }})();</script>
</body></html>"""
            with open(html_filename, 'w', encoding='utf-8') as f: f.write(full_html)
            print(f"✅ '{html_filename}' 파일 저장 완료 (자동 새로고침 50초).")
            return True
        except Exception as e:
            print(f"🚨 HTML 파일 저장/수정 오류: {e}"); traceback.print_exc(); return False


# ==================================
# 6단계: GitHub 자동 업로드 함수 (메인 + 포스트잇 동시 업로드)
# ==================================
def upload_to_github():
    print("\n--- [6단계] GitHub 저장소 변경사항 업로드 시도 ---")
    if not os.path.isdir(GIT_REPO_PATH):
        print(f"🚨 GitHub 저장소 경로 '{GIT_REPO_PATH}' 없음."); return False
    try:
        files_to_push = [
            os.path.basename(HTML_FILENAME_IN_REPO),
            os.path.basename(POSTIT_FILENAME_IN_REPO)
        ]
        existing_files = [f for f in files_to_push if os.path.exists(os.path.join(GIT_REPO_PATH, f))]
        if not existing_files:
            print("🚨 업로드할 HTML 파일이 없습니다. 업로드 건너뜀."); return False

        # safe.directory 문제(오류 128) 예방. 실패해도 본 작업은 계속한다.
        subprocess.run(["git", "config", "--global", "--add", "safe.directory", GIT_REPO_PATH],
                       capture_output=True, text=True, encoding='utf-8')
        subprocess.run(["git", "add"] + existing_files, cwd=GIT_REPO_PATH, check=True, capture_output=True, text=True, encoding='utf-8')
        status_result = subprocess.run(["git", "status", "--porcelain"], cwd=GIT_REPO_PATH, check=True, capture_output=True, text=True, encoding='utf-8')
        if any(f in status_result.stdout for f in existing_files):
            commit_message = f"Update data at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}" 
            subprocess.run(["git", "commit", "-m", commit_message], cwd=GIT_REPO_PATH, check=True, capture_output=True, text=True, encoding='utf-8')
            print("          - git push 시도 중...")
            subprocess.run(["git", "push"], cwd=GIT_REPO_PATH, check=True, capture_output=True, text=True, encoding='utf-8', timeout=60)
            print("          - git push 완료."); print("✅ GitHub 업로드 성공! (메인 대시보드 + 포스트잇 위젯)")
        else:
            print("          - 변경사항 없어 커밋/푸시 건너뜀."); print("✅ GitHub 업로드 필요 없음 (변경사항 없음).")
        return True
    except subprocess.TimeoutExpired:
        print("🚨 Git push 시간 초과 (60초)."); return False
    except subprocess.CalledProcessError as e:
        # 원인(stderr)을 숨기지 않는다. 단, 비밀값이 들어갈 일은 없는 git 출력만 보여 준다.
        print(f"🚨 Git 명령어 오류 (종료코드 {e.returncode}): {' '.join(e.cmd) if isinstance(e.cmd, list) else e.cmd}")
        if e.stderr:
            print(f"   stderr: {e.stderr.strip()}")
        if e.stdout:
            print(f"   stdout: {e.stdout.strip()}")
        print("   힌트: git 사용자 정보(user.name/user.email) 미설정이면 커밋이 오류 128로 실패합니다.")
        return False
    except Exception as e:
        print(f"🚨 GitHub 업로드 중 오류: {e}"); traceback.print_exc(); return False


# ==================================
# 7단계: 장 시간 확인 함수
# ==================================
def check_market_open():
    now = datetime.now()
    weekday = now.weekday()
    market_open = now.replace(hour=9, minute=0, second=0, microsecond=0)
    market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
    next_open_time = None
    run_now = False
    wait_message = ""

    if weekday >= 5: 
        run_now = False
        wait_message = "휴일. 다음 개장 대기"
        next_open_day = now.date()
        while True:
            next_open_day += timedelta(days=1)
            if next_open_day.weekday() < 5:
                break
        next_open_time = datetime.combine(next_open_day, datetime.min.time().replace(hour=9, minute=0, second=0))
    elif market_open <= now < market_close:
        run_now = True
        wait_message = "장중 50초 대기" 
        next_open_time = None 
    elif now < market_open:
        run_now = False
        wait_message = "장 시작 전 대기"
        next_open_time = market_open
    else:
        run_now = False
        wait_message = "장 마감. 다음 개장 대기"
        next_open_day = now.date() + timedelta(days=1)
        next_open_time_calc = datetime.combine(next_open_day, datetime.min.time().replace(hour=9, minute=0, second=0))
        if next_open_time_calc.weekday() == 5: 
            next_open_time_calc += timedelta(days=2)
        elif next_open_time_calc.weekday() == 6: 
            next_open_time_calc += timedelta(days=1)
        next_open_time = next_open_time_calc

    return run_now, wait_message, next_open_time


# ==================================
# 메인 실행 함수
# ==================================
def main():
    print("--- 프로그램 시작 ---")
    api_headers = None
    next_market_open_time = None 
    kiwoom_theme_map_cached = None
    
    last_intraday_snapshot = None
    closed_snapshot_synced = False
    
    try:
        print("--- 프로그램 초기화: API 헤더 로드 ---")
        api_headers = get_api_headers(retry_login=True)
        print("✅ API 헤더 (토큰) 로드 성공.")
        
        print("--- 프로그램 초기화: '전체 테마 지도' 로드 ---")
        kiwoom_theme_map_cached = load_master_theme_map()
        if kiwoom_theme_map_cached is None:
            print("ℹ️ 로컬 'all_theme_map.json' 없음 -> 키움 API로 전체 테마 지도 생성 시도...")
            kiwoom_theme_map_cached = map_theme_stocks(api_headers)
        if kiwoom_theme_map_cached is None: 
            print("🚨 1단계 (초기화) 실패. 프로그램 종료."); 
            return 
        print(f"✅ 전체 {len(kiwoom_theme_map_cached)}개 테마-종목 매핑 캐시 완료.")
    except Exception as e:
        print(f"🚨 프로그램 초기화 실패: {e}\n🚨 login.py 실행 필요. 프로그램 종료.");
        return 

    kospi_100_codes = KOSPI_100_CODES
    kosdaq_50_codes = KOSDAQ_50_CODES

    def collect_market_snapshot(headers, theme_map):
        s_to_t_lookup = {}
        for t_name, s_codes in theme_map.items():
            for s_code in s_codes:
                if s_code not in s_to_t_lookup:
                    s_to_t_lookup[s_code] = []
                s_to_t_lookup[s_code].append(t_name)

        news_d = get_breaking_news()
        idx_d = get_index_data(headers)
        mkt_sup_d = get_market_supply(headers)
        stk_cache = get_filtered_stock_cache(headers)

        cat_raw = {}
        sup_raw = {}
        if stk_cache:
            cat_raw = get_theme_data(theme_map, stk_cache, kospi_100_codes, kosdaq_50_codes)
            if cat_raw:
                sup_raw = get_supply_for_top_5(cat_raw, headers)

        r_map = get_category_rename_map()
        cat_renamed = rename_categories(cat_raw, r_map)
        sup_renamed = rename_categories(sup_raw, r_map)
        ld_popup_html, ld_stocks_list = generate_leader_report_html(headers, s_to_t_lookup)

        return {
            "category_data": cat_renamed,
            "supply_data": sup_renamed,
            "index_data": idx_d,
            "market_supply_data": mkt_sup_d,
            "leader_stocks": ld_stocks_list,
            "leader_popup_html": ld_popup_html,
            "news_data": news_d
        }

    while True:
        global last_trend_reset_date, supply_trend_data, initial_supply_values
        
        start_loop_time = time.time()
        now_for_check = datetime.now()
        current_dt_str = now_for_check.strftime('%Y-%m-%d %H:%M')
        
        today_str = now_for_check.strftime("%Y%m%d")
        if last_trend_reset_date != today_str:
            if now_for_check.hour < 9 or (last_trend_reset_date is not None and now_for_check.hour < 1):
                print(f"--- [TREND] 날짜 변경/초기화 감지 ({today_str}). 수급/지수 추이 데이터 초기화 ---")
                supply_trend_data = {"KOSPI": [], "KOSDAQ": []}
                initial_supply_values = {"KOSPI": None, "KOSDAQ": None} 
                last_trend_reset_date = today_str
                closed_snapshot_synced = False

        run_treemap_now, wait_message, next_market_open_time_from_check = check_market_open()
        if next_market_open_time_from_check:
            next_market_open_time = next_market_open_time_from_check

        try:
            if run_treemap_now:
                closed_snapshot_synced = False
                print(f"\n--- {current_dt_str} | 장중 실행 ---")
                try:
                    api_headers = get_api_headers(retry_login=True)
                except Exception as e:
                    print(f"🚨 API 헤더 로드 실패: {e}\n🚨 10분 후 재시도.");
                    time.sleep(600); continue 

                if kiwoom_theme_map_cached is None: 
                    time.sleep(600); continue

                snap = collect_market_snapshot(api_headers, kiwoom_theme_map_cached)
                snap["captured_dt_str"] = current_dt_str
                last_intraday_snapshot = snap

                time_str = now_for_check.strftime("%H:%M")
                k_index_info = snap["index_data"].get("KOSPI", {})
                k_supply_info = snap["market_supply_data"].get("KOSPI") 
                if k_index_info and k_supply_info and k_index_info.get("raw_value", 0.0) > 0:
                    if initial_supply_values["KOSPI"] is None:
                        initial_supply_values["KOSPI"] = k_supply_info
                    base_k = initial_supply_values["KOSPI"]
                    supply_trend_data["KOSPI"].append({
                        "time": time_str,
                        "index": k_index_info.get("raw_value", 0.0),
                        "ind": k_supply_info.get("ind", 0) - base_k.get("ind", 0),
                        "for": k_supply_info.get("for", 0) - base_k.get("for", 0),
                        "inst": k_supply_info.get("inst", 0) - base_k.get("inst", 0)
                    })

                q_index_info = snap["index_data"].get("KOSDAQ", {})
                q_supply_info = snap["market_supply_data"].get("KOSDAQ")
                if q_index_info and q_supply_info and q_index_info.get("raw_value", 0.0) > 0:
                    if initial_supply_values["KOSDAQ"] is None:
                        initial_supply_values["KOSDAQ"] = q_supply_info
                    base_q = initial_supply_values["KOSDAQ"]
                    supply_trend_data["KOSDAQ"].append({
                        "time": time_str,
                        "index": q_index_info.get("raw_value", 0.0),
                        "ind": q_supply_info.get("ind", 0) - base_q.get("ind", 0),
                        "for": q_supply_info.get("for", 0) - base_q.get("for", 0),
                        "inst": q_supply_info.get("inst", 0) - base_q.get("inst", 0)
                    })

                save_success = visualize_treemap(
                    snap["category_data"],  
                    snap["supply_data"],   
                    snap["index_data"],
                    snap["news_data"],
                    supply_trend_data, 
                    current_dt_str, 
                    is_market_closed=False, 
                    next_open_time=None,
                    leader_popup_html=snap["leader_popup_html"]
                )

                postit_success = generate_postit_html(
                    POSTIT_FILENAME_IN_REPO,
                    snap["category_data"],
                    snap["supply_data"],
                    snap["index_data"],
                    snap["leader_stocks"],
                    snap["news_data"],
                    current_dt_str,
                    is_market_closed=False
                )

                if save_success or postit_success:
                    upload_to_github()
            
            else:
                if last_intraday_snapshot is None and not closed_snapshot_synced:
                    print(f"\n--- {current_dt_str} | 장 외 시간: 당일 최종 마감 데이터 1회 조회 ---")
                    try:
                        api_headers = get_api_headers(retry_login=True)
                        snap = collect_market_snapshot(api_headers, kiwoom_theme_map_cached)
                        snap["captured_dt_str"] = f"{now_for_check.strftime('%Y-%m-%d')} 15:30"
                        if snap["category_data"] or snap["index_data"].get("KOSPI", {}).get("value") != "N/A" or snap["news_data"]:
                            last_intraday_snapshot = snap
                    except Exception as e:
                        print(f"⚠️ 장 외 데이터 조회 실패: {e}")

                if last_intraday_snapshot and not closed_snapshot_synced:
                    print(f"\n--- {current_dt_str} | 장 마감 최종 순위 데이터 메인 & 포스트잇 반영 ---")
                    snap = last_intraday_snapshot
                    captured_str = snap.get("captured_dt_str", current_dt_str)

                    save_success = False
                    if snap["category_data"]:
                        save_success = visualize_treemap(
                            snap["category_data"],
                            snap["supply_data"],
                            snap["index_data"],
                            snap["news_data"],
                            supply_trend_data,
                            captured_str,
                            is_market_closed=False,
                            next_open_time=None,
                            leader_popup_html=snap["leader_popup_html"]
                        )

                    postit_success = generate_postit_html(
                        POSTIT_FILENAME_IN_REPO,
                        snap["category_data"],
                        snap["supply_data"],
                        snap["index_data"],
                        snap["leader_stocks"],
                        snap["news_data"],
                        captured_str,
                        is_market_closed=True
                    )
                    if save_success or postit_success:
                        upload_to_github()
                    closed_snapshot_synced = True
                else:
                    print(f"\n--- {current_dt_str} | 장 마감 (당일 최종 데이터 유지 중) ---")

        except Exception as e:
            print(f"🚨 메인 루프 실행 중 오류: {e}"); traceback.print_exc()

        # 하루 실행 모드(Actions): 종료 시각이 지나고 마감 반영까지 끝났으면 루프 종료.
        if EXIT_AFTER and datetime.now().strftime("%H:%M") >= EXIT_AFTER and closed_snapshot_synced:
            print(f"--- 종료 시각({EXIT_AFTER}) 도달, 마감 반영 완료. 프로그램 종료 ---")
            break
        if EXIT_AFTER and datetime.now().strftime("%H:%M") >= "16:00":
            print("--- 16:00 도달, 프로그램 종료 ---")
            break

        wait_seconds = 0; now = datetime.now()
        if run_treemap_now:
            elapsed_time = time.time() - start_loop_time
            wait_seconds = max(10, 50 - elapsed_time) 
            next_run_time_dt = now + timedelta(seconds=wait_seconds)
            print(f"\n--- {wait_message} | {wait_seconds:.1f}초 대기 (다음 갱신: {next_run_time_dt.strftime('%H:%M:%S')}) ---")
        else:
            if next_market_open_time:
                wait_seconds = max(1, (next_market_open_time - now).total_seconds())
                wait_interval = 600 
                if wait_seconds >= wait_interval:
                    wait_seconds = wait_interval
            if wait_seconds <= 0:
                wait_seconds = 600
            print(f"\n--- {wait_message} ({wait_seconds:.0f}초 후 재확인) ---")
                
        time.sleep(wait_seconds)

if __name__ == '__main__':
    main()