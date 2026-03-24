"""한국투자증권 API 브로커. 모의투자 및 실거래 지원."""

import hashlib
import json
import logging
import os
import time
from datetime import datetime
from uuid import uuid4

import requests

from core.exceptions import BrokerError, OrderExecutionError
from core.models import Direction, MarketType, OrderStatus, TradeOrder, TradeResult
from execution.broker_base import BrokerBase

log = logging.getLogger(__name__)

# 한투 API 베이스 URL
KIS_BASE_REAL = "https://openapi.koreainvestment.com:9443"
KIS_BASE_MOCK = "https://openapivts.koreainvestment.com:29443"


class KISBroker(BrokerBase):
    """
    한국투자증권 Open API 브로커.

    환경변수:
        KIS_APP_KEY: 앱 키
        KIS_APP_SECRET: 앱 시크릿
        KIS_ACCOUNT_NO: 계좌번호 (8자리-2자리, 예: 50123456-01)
        KIS_MOCK: "true"면 모의투자 서버 사용
    """

    def __init__(
        self,
        app_key: str = "",
        app_secret: str = "",
        account_no: str = "",
        mock: bool = True,
    ):
        self.app_key = app_key or os.getenv("KIS_APP_KEY", "")
        self.app_secret = app_secret or os.getenv("KIS_APP_SECRET", "")
        self.account_no = account_no or os.getenv("KIS_ACCOUNT_NO", "")
        self.mock = mock if mock else os.getenv("KIS_MOCK", "true").lower() == "true"

        self.base_url = KIS_BASE_MOCK if self.mock else KIS_BASE_REAL
        self._access_token = ""
        self._token_expires = 0

        if not all([self.app_key, self.app_secret, self.account_no]):
            log.warning("KIS API 키 미설정. 실거래 불가.")

    @property
    def _account_prefix(self) -> str:
        return self.account_no.split("-")[0] if "-" in self.account_no else self.account_no[:8]

    @property
    def _account_suffix(self) -> str:
        return self.account_no.split("-")[1] if "-" in self.account_no else self.account_no[8:]

    def _get_token(self) -> str:
        """OAuth 토큰 발급/갱신."""
        if self._access_token and time.time() < self._token_expires:
            return self._access_token

        url = f"{self.base_url}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
        }

        try:
            resp = requests.post(url, json=body, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            self._access_token = data["access_token"]
            # 토큰 유효기간: 보통 24시간, 안전하게 23시간으로 설정
            self._token_expires = time.time() + 23 * 3600
            log.info("KIS 토큰 발급 완료")
            return self._access_token
        except Exception as e:
            raise BrokerError(f"KIS 토큰 발급 실패: {e}") from e

    def _headers(self, tr_id: str, hashkey: str = "") -> dict:
        """API 요청 헤더."""
        token = self._get_token()
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "authorization": f"Bearer {token}",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
            "tr_id": tr_id,
        }
        if hashkey:
            headers["hashkey"] = hashkey
        return headers

    def _get_hashkey(self, body: dict) -> str:
        """해시키 발급 (주문 시 필요)."""
        url = f"{self.base_url}/uapi/hashkey"
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
        }
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=10)
            return resp.json().get("HASH", "")
        except Exception:
            return ""

    def place_order(self, order: TradeOrder) -> TradeResult:
        """주문 실행."""
        if not self.app_key:
            return TradeResult(
                order_id=order.order_id, status=OrderStatus.FAILED,
                notes="KIS API 키 미설정",
            )

        # 매수/매도 TR ID
        if order.direction == Direction.BUY:
            tr_id = "VTTC0802U" if self.mock else "TTTC0802U"
        else:
            tr_id = "VTTC0801U" if self.mock else "TTTC0801U"

        body = {
            "CANO": self._account_prefix,
            "ACNT_PRDT_CD": self._account_suffix,
            "PDNO": order.ticker,
            "ORD_DVSN": "01" if order.order_type == "market" else "00",
            "ORD_QTY": str(order.quantity),
            "ORD_UNPR": "0" if order.order_type == "market" else str(int(order.limit_price or 0)),
        }

        hashkey = self._get_hashkey(body)
        headers = self._headers(tr_id, hashkey)

        try:
            url = f"{self.base_url}/uapi/domestic-stock/v1/trading/order-cash"
            resp = requests.post(url, json=body, headers=headers, timeout=15)
            data = resp.json()

            if data.get("rt_cd") == "0":
                broker_order_id = data.get("output", {}).get("ODNO", "")
                log.info(f"KIS 주문 접수: {order.ticker} {order.direction.value} x{order.quantity} (주문번호: {broker_order_id})")
                return TradeResult(
                    order_id=order.order_id,
                    status=OrderStatus.FILLED,
                    filled_quantity=order.quantity,
                    filled_price=float(body["ORD_UNPR"]) if body["ORD_UNPR"] != "0" else 0,
                    executed_at=datetime.now(),
                    broker_order_id=broker_order_id,
                )
            else:
                msg = data.get("msg1", "알 수 없는 오류")
                log.error(f"KIS 주문 실패: {msg}")
                return TradeResult(
                    order_id=order.order_id, status=OrderStatus.REJECTED,
                    notes=msg,
                )
        except Exception as e:
            log.error(f"KIS 주문 에러: {e}")
            return TradeResult(
                order_id=order.order_id, status=OrderStatus.FAILED,
                notes=str(e),
            )

    def get_order_status(self, broker_order_id: str) -> dict:
        """주문 상태 조회."""
        if not self.app_key:
            return {"status": "UNKNOWN", "error": "API 키 미설정"}

        tr_id = "VTTC8001R" if self.mock else "TTTC8001R"
        params = {
            "CANO": self._account_prefix,
            "ACNT_PRDT_CD": self._account_suffix,
            "ODNO": broker_order_id,
        }
        headers = self._headers(tr_id)

        try:
            url = f"{self.base_url}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
            resp = requests.get(url, params=params, headers=headers, timeout=10)
            return resp.json()
        except Exception as e:
            return {"status": "ERROR", "error": str(e)}

    def get_balance(self) -> dict:
        """잔고 조회."""
        if not self.app_key:
            return {"cash": 0, "positions": [], "total_value": 0}

        tr_id = "VTTC8434R" if self.mock else "TTTC8434R"
        params = {
            "CANO": self._account_prefix,
            "ACNT_PRDT_CD": self._account_suffix,
            "AFHR_FLPR_YN": "N",
            "OFL_YN": "",
            "INQR_DVSN": "02",
            "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N",
            "FNCG_AMT_AUTO_RDPT_YN": "N",
            "PRCS_DVSN": "00",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        }
        headers = self._headers(tr_id)

        try:
            url = f"{self.base_url}/uapi/domestic-stock/v1/trading/inquire-balance"
            resp = requests.get(url, params=params, headers=headers, timeout=10)
            data = resp.json()

            positions = []
            for item in data.get("output1", []):
                if int(item.get("hldg_qty", "0")) > 0:
                    positions.append({
                        "ticker": item.get("pdno", ""),
                        "name": item.get("prdt_name", ""),
                        "quantity": int(item.get("hldg_qty", "0")),
                        "avg_price": float(item.get("pchs_avg_pric", "0")),
                        "current_price": float(item.get("prpr", "0")),
                        "pnl": float(item.get("evlu_pfls_amt", "0")),
                        "pnl_pct": float(item.get("evlu_pfls_rt", "0")),
                    })

            output2 = data.get("output2", [{}])
            summary = output2[0] if output2 else {}
            cash = float(summary.get("dnca_tot_amt", "0"))
            total = float(summary.get("tot_evlu_amt", "0"))

            return {
                "cash": cash,
                "positions": positions,
                "total_value": total if total > 0 else cash,
            }
        except Exception as e:
            log.error(f"KIS 잔고 조회 실패: {e}")
            return {"cash": 0, "positions": [], "total_value": 0}

    def get_current_price(self, ticker: str) -> float:
        """현재가 조회."""
        if not self.app_key:
            return 0.0

        tr_id = "FHKST01010100"
        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": ticker,
        }
        headers = self._headers(tr_id)

        try:
            url = f"{self.base_url}/uapi/domestic-stock/v1/quotations/inquire-price"
            resp = requests.get(url, params=params, headers=headers, timeout=10)
            data = resp.json()
            output = data.get("output", {})
            return float(output.get("stck_prpr", "0"))
        except Exception as e:
            log.error(f"KIS 현재가 조회 실패 ({ticker}): {e}")
            return 0.0

    def cancel_order(self, broker_order_id: str) -> bool:
        """주문 취소."""
        if not self.app_key:
            return False

        tr_id = "VTTC0803U" if self.mock else "TTTC0803U"
        body = {
            "CANO": self._account_prefix,
            "ACNT_PRDT_CD": self._account_suffix,
            "KRX_FWDG_ORD_ORGNO": "",
            "ORGN_ODNO": broker_order_id,
            "ORD_DVSN": "00",
            "RVSE_CNCL_DVSN_CD": "02",  # 취소
            "ORD_QTY": "0",  # 전량
            "ORD_UNPR": "0",
            "QTY_ALL_ORD_YN": "Y",
        }

        hashkey = self._get_hashkey(body)
        headers = self._headers(tr_id, hashkey)

        try:
            url = f"{self.base_url}/uapi/domestic-stock/v1/trading/order-rvsecncl"
            resp = requests.post(url, json=body, headers=headers, timeout=10)
            data = resp.json()
            return data.get("rt_cd") == "0"
        except Exception as e:
            log.error(f"KIS 주문 취소 실패: {e}")
            return False
