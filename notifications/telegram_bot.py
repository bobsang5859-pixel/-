"""텔레그램 알림."""

import logging
import os

import requests

log = logging.getLogger(__name__)


class TelegramNotifier:
    """텔레그램 봇으로 알림 전송."""

    def __init__(
        self,
        token: str | None = None,
        chat_id: str | None = None,
    ):
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID", "")
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str) -> bool:
        """메시지 전송. 실패해도 예외를 던지지 않는다."""
        if not self.enabled:
            log.debug("텔레그램 알림 비활성화 (토큰/챗ID 미설정)")
            return False

        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "Markdown",
        }

        try:
            resp = requests.post(url, json=payload, timeout=10)
            if resp.status_code == 200:
                return True
            log.warning(f"텔레그램 전송 실패: {resp.status_code} {resp.text[:200]}")
            return False
        except Exception as e:
            log.error(f"텔레그램 전송 에러: {e}")
            return False

    def send_proposal_alert(self, count: int) -> bool:
        return self.send(f"*AI 투자 시스템*\n{count}건의 거래 제안이 대기 중입니다.")

    def send_trade_result(
        self, ticker: str, direction: str, quantity: int, price: float
    ) -> bool:
        return self.send(
            f"*거래 체결*\n{direction} {ticker} x{quantity} @ {price:,.0f}"
        )

    def send_error(self, error_msg: str) -> bool:
        return self.send(f"*시스템 에러*\n{error_msg}")

    def send_kill_switch(self, reason: str) -> bool:
        return self.send(f"*KILL SWITCH 발동*\n{reason}")
