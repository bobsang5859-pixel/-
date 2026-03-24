"""데이터 수집기. yfinance, FMP API, DART API에서 시세/재무 데이터 수집."""

import logging
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

from core.constants import MIN_HISTORY_DAYS
from core.exceptions import DataCollectionError, InsufficientDataError
from core.models import MarketType

log = logging.getLogger(__name__)


def _fix_ssl_for_korean_paths() -> None:
    """
    한글 사용자명 환경에서 curl_cffi SSL 인증서 경로 문제를 해결한다.
    certifi의 cacert.pem을 ASCII 전용 경로에 복사하고 CURL_CA_BUNDLE을 설정.
    """
    try:
        import certifi
    except ImportError:
        return

    ca_src = certifi.where()
    # 이미 ASCII 경로이면 불필요
    try:
        ca_src.encode("ascii")
        return
    except UnicodeEncodeError:
        pass

    ca_dst = Path(r"C:\ProgramData\cacert.pem")
    if not ca_dst.exists():
        try:
            shutil.copy2(ca_src, ca_dst)
            log.info(f"SSL 인증서 복사: {ca_dst}")
        except PermissionError:
            log.warning("SSL 인증서 복사 실패 (권한 부족). 관리자 권한으로 한 번 실행 필요.")
            return

    os.environ["CURL_CA_BUNDLE"] = str(ca_dst)


_fix_ssl_for_korean_paths()


class DataCollector:
    """시세 및 재무 데이터 수집."""

    def __init__(self, fmp_api_key: str = "", dart_api_key: str = ""):
        self.fmp_api_key = fmp_api_key
        self.dart_api_key = dart_api_key

    def get_price_history(
        self,
        ticker: str,
        market: MarketType,
        days: int = 200,
    ) -> pd.DataFrame:
        """
        OHLCV 시세 데이터를 가져온다.

        Args:
            ticker: 종목 코드 (KR: "005930.KS", US: "AAPL")
            market: 시장 구분
            days: 가져올 일수

        Returns:
            DataFrame with columns: Open, High, Low, Close, Volume
        """
        yf_ticker = self._to_yfinance_ticker(ticker, market)
        end = datetime.now()
        start = end - timedelta(days=int(days * 1.5))  # 주말/공휴일 보정

        try:
            data = yf.download(
                yf_ticker,
                start=start.strftime("%Y-%m-%d"),
                end=end.strftime("%Y-%m-%d"),
                progress=False,
                auto_adjust=True,
            )
        except Exception as e:
            raise DataCollectionError(f"yfinance 데이터 수집 실패 ({yf_ticker}): {e}") from e

        if data.empty:
            raise DataCollectionError(f"데이터 없음: {yf_ticker}")

        # MultiIndex 컬럼 처리 (yfinance 1.x가 항상 MultiIndex 반환)
        if isinstance(data.columns, pd.MultiIndex):
            data.columns = data.columns.get_level_values(0)
            # 중복 컬럼명 제거 (단일 종목이면 Ticker 레벨 불필요)
            data = data.loc[:, ~data.columns.duplicated()]

        # 최소 데이터 확인
        if len(data) < MIN_HISTORY_DAYS:
            raise InsufficientDataError(
                f"{yf_ticker}: {len(data)}일 데이터 (최소 {MIN_HISTORY_DAYS}일 필요)"
            )

        return data.tail(days)

    def get_fundamentals_fmp(self, ticker: str) -> dict:
        """FMP API에서 미국 주식 펀더멘털 데이터를 가져온다."""
        if not self.fmp_api_key:
            log.warning("FMP API 키 미설정. 펀더멘털 데이터 건너뜀.")
            return {}

        url = f"https://financialmodelingprep.com/api/v3/ratios-ttm/{ticker}"
        params = {"apikey": self.fmp_api_key}

        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if not data:
                return {}
            ratios = data[0]
            return {
                "per": ratios.get("peRatioTTM"),
                "pbr": ratios.get("priceToBookRatioTTM"),
                "roe": ratios.get("returnOnEquityTTM"),
                "debt_ratio": ratios.get("debtEquityRatioTTM"),
                "dividend_yield": ratios.get("dividendYielTTM"),
            }
        except Exception as e:
            log.error(f"FMP API 실패 ({ticker}): {e}")
            return {}

    def get_fundamentals_dart(self, corp_code: str) -> dict:
        """DART API에서 한국 주식 펀더멘털 데이터를 가져온다."""
        if not self.dart_api_key:
            log.warning("DART API 키 미설정. 한국 펀더멘털 데이터 건너뜀.")
            return {}

        url = "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"
        params = {
            "crtfc_key": self.dart_api_key,
            "corp_code": corp_code,
            "bsns_year": str(datetime.now().year - 1),
            "reprt_code": "11011",  # 사업보고서
            "fs_div": "CFS",  # 연결재무제표
        }

        try:
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") != "000":
                log.warning(f"DART API 응답 오류: {data.get('message')}")
                return {}
            return self._parse_dart_financials(data.get("list", []))
        except Exception as e:
            log.error(f"DART API 실패 ({corp_code}): {e}")
            return {}

    def get_market_cap(self, ticker: str, market: MarketType) -> float | None:
        """시가총액 조회."""
        yf_ticker = self._to_yfinance_ticker(ticker, market)
        try:
            info = yf.Ticker(yf_ticker).info
            return info.get("marketCap")
        except Exception:
            return None

    def _to_yfinance_ticker(self, ticker: str, market: MarketType) -> str:
        """시장에 맞는 yfinance 티커 형식으로 변환."""
        if market == MarketType.KR:
            # 한국 종목은 .KS (코스피) 또는 .KQ (코스닥) 접미사
            if not ticker.endswith((".KS", ".KQ")):
                return f"{ticker}.KS"
        return ticker

    def _parse_dart_financials(self, items: list) -> dict:
        """DART API 응답에서 주요 재무 지표 추출."""
        result = {}
        for item in items:
            name = item.get("account_nm", "")
            value_str = item.get("thstrm_amount", "0").replace(",", "")
            try:
                value = float(value_str) if value_str else 0
            except ValueError:
                continue

            if "매출액" in name:
                result["revenue"] = value
            elif "영업이익" in name and "영업이익률" not in name:
                result["operating_income"] = value
            elif "당기순이익" in name:
                result["net_income"] = value
            elif "자산총계" in name:
                result["total_assets"] = value
            elif "부채총계" in name:
                result["total_liabilities"] = value
            elif "자본총계" in name:
                result["total_equity"] = value

        # 비율 계산
        equity = result.get("total_equity", 0)
        if equity > 0:
            result["roe"] = result.get("net_income", 0) / equity
            result["debt_ratio"] = result.get("total_liabilities", 0) / equity

        return result
