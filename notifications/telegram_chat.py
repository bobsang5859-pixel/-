"""텔레그램 챗봇. 대화형 투자 시스템 제어."""

import io
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from risk.kill_switch import KillSwitch

log = logging.getLogger(__name__)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ALLOWED_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID", "0"))
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:12b")


def _auth(func):
    """인증 데코레이터. 허가된 chat_id만 허용."""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if ALLOWED_CHAT_ID and update.effective_chat.id != ALLOWED_CHAT_ID:
            await update.message.reply_text("⛔ 권한 없음.")
            return
        return await func(update, context)
    return wrapper


@_auth
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📊 *AI 투자 시스템 봇*\n\n"
        "사용 가능한 명령어:\n"
        "/status — 시스템 상태\n"
        "/portfolio — 포트폴리오 현황\n"
        "/analyze — 즉시 분석 실행\n"
        "/proposals — 최근 AI 제안\n"
        "/killswitch — Kill Switch 상태\n"
        "/kill\\_on — Kill Switch 발동\n"
        "/kill\\_off — Kill Switch 해제\n"
        "/backtest — 최근 백테스트 요약\n"
        "/help — 도움말",
        parse_mode="Markdown",
    )


@_auth
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ks = KillSwitch()
    ks_status = "🚨 활성 (거래 중단)" if ks.is_active() else "✅ 정상"
    ai_mode = "Claude API" if os.getenv("ANTHROPIC_API_KEY") else "Mock (규칙 기반)"
    kis_mode = "한투 연결" if os.getenv("KIS_APP_KEY") else "Mock 브로커"

    db_path = Path(__file__).parent.parent / "data.db"
    db_size = f"{db_path.stat().st_size / 1024:.0f} KB" if db_path.exists() else "없음"

    await update.message.reply_text(
        f"📊 *시스템 상태*\n\n"
        f"Kill Switch: {ks_status}\n"
        f"AI 모드: {ai_mode}\n"
        f"브로커: {kis_mode}\n"
        f"DB: {db_size}\n"
        f"시각: {datetime.now().strftime('%H:%M:%S')}",
        parse_mode="Markdown",
    )


@_auth
async def cmd_portfolio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        from storage.database import Database
        from storage.models_db import PositionRecord
        db = Database()
        session = db.get_session()
        positions = session.query(PositionRecord).filter(PositionRecord.closed_at.is_(None)).all()

        if not positions:
            await update.message.reply_text("📭 보유 포지션 없음.")
            session.close()
            return

        lines = ["📊 *보유 포지션*\n"]
        for p in positions:
            pnl_pct = ((p.current_price or p.avg_entry_price) - p.avg_entry_price) / p.avg_entry_price * 100 if p.avg_entry_price else 0
            lines.append(f"• {p.ticker} | {p.quantity}주 | {pnl_pct:+.1f}%")

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        session.close()
    except Exception as e:
        await update.message.reply_text(f"❌ 오류: {e}")


@_auth
async def cmd_analyze(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 분석 시작... (1~2분 소요)")
    try:
        from main import TradingSystem
        from core.models import MarketType

        system = TradingSystem()
        proposals = system.run_analysis(MarketType.US)

        if proposals:
            lines = [f"📋 *분석 완료: {len(proposals)}건 제안*\n"]
            for p in proposals:
                prop = p["proposal"]
                emoji = "🟢" if prop.direction.value == "BUY" else "🔴"
                lines.append(
                    f"{emoji} {prop.ticker} {prop.direction.value} "
                    f"(신뢰도 {prop.confidence:.0%})\n"
                    f"   {prop.reasoning[:60]}..."
                )
            await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        else:
            await update.message.reply_text("📋 분석 완료. 신규 제안 없음 (HOLD).")
    except Exception as e:
        await update.message.reply_text(f"❌ 분석 실패: {e}")


@_auth
async def cmd_proposals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        from storage.database import Database
        from storage.models_db import AIProposalRecord
        db = Database()
        session = db.get_session()
        proposals = (
            session.query(AIProposalRecord)
            .order_by(AIProposalRecord.created_at.desc())
            .limit(5)
            .all()
        )

        if not proposals:
            await update.message.reply_text("📭 AI 제안 내역 없음.")
            session.close()
            return

        lines = ["📋 *최근 AI 제안 (5건)*\n"]
        for p in proposals:
            emoji = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}.get(p.direction, "⚪")
            lines.append(
                f"{emoji} {p.ticker} {p.direction} "
                f"({p.confidence:.0%}) — {p.created_at.strftime('%m/%d %H:%M')}"
            )

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        session.close()
    except Exception as e:
        await update.message.reply_text(f"❌ 오류: {e}")


@_auth
async def cmd_killswitch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ks = KillSwitch()
    if ks.is_active():
        await update.message.reply_text("🚨 *Kill Switch 활성 상태*\n모든 거래가 중단되었습니다.\n해제: /kill\\_off", parse_mode="Markdown")
    else:
        await update.message.reply_text("✅ Kill Switch 비활성 (정상 운영)\n발동: /kill\\_on", parse_mode="Markdown")


@_auth
async def cmd_kill_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ks = KillSwitch()
    ks.activate("텔레그램에서 수동 발동")
    await update.message.reply_text("🚨 *Kill Switch 발동!*\n모든 거래가 중단됩니다.", parse_mode="Markdown")


@_auth
async def cmd_kill_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ks = KillSwitch()
    ks.deactivate()
    await update.message.reply_text("✅ Kill Switch 해제. 거래 재개됩니다.", parse_mode="Markdown")


@_auth
async def cmd_backtest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📈 백테스트 실행:\n"
        "`python scripts/run_backtest.py`\n\n"
        "텔레그램에서 직접 실행은 시간이 오래 걸려 지원하지 않습니다.",
        parse_mode="Markdown",
    )


@_auth
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, context)


@_auth
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """일반 메시지 처리."""
    text = update.message.text.strip().lower()

    if any(w in text for w in ["상태", "status"]):
        await cmd_status(update, context)
    elif any(w in text for w in ["포지션", "보유", "잔고", "portfolio"]):
        await cmd_portfolio(update, context)
    elif any(w in text for w in ["분석", "analyze", "실행"]):
        await cmd_analyze(update, context)
    elif any(w in text for w in ["제안", "추천", "proposals"]):
        await cmd_proposals(update, context)
    elif any(w in text for w in ["킬", "kill", "중단", "멈춰"]):
        await cmd_killswitch(update, context)
    else:
        # Ollama 자유 대화
        await chat_with_ai(update, context)


# 대화 히스토리 (chat_id별)
_chat_history: dict[int, list[dict]] = {}


@_auth
async def chat_with_ai(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ollama gemma3:12b로 자유 대화."""
    user_text = update.message.text.strip()
    chat_id = update.effective_chat.id

    # 히스토리 관리 (최근 10턴)
    if chat_id not in _chat_history:
        _chat_history[chat_id] = []
    _chat_history[chat_id].append({"role": "user", "content": user_text})
    if len(_chat_history[chat_id]) > 20:
        _chat_history[chat_id] = _chat_history[chat_id][-20:]

    messages = [
        {"role": "system", "content": (
            "당신은 AI 투자 시스템의 비서입니다. 한국어로 대화합니다. "
            "투자, 주식, 경제에 대한 질문에 답하고, 일상 대화도 합니다. "
            "친근하고 간결하게 답하세요. 투자 조언 시 항상 리스크를 언급하세요."
        )},
    ] + _chat_history[chat_id]

    try:
        import requests as req
        resp = req.post(
            f"{OLLAMA_URL}/api/chat",
            json={"model": OLLAMA_MODEL, "messages": messages, "stream": False,
                  "options": {"temperature": 0.7, "num_predict": 500}},
            timeout=120,
        )
        resp.raise_for_status()
        ai_text = resp.json().get("message", {}).get("content", "")

        if ai_text:
            _chat_history[chat_id].append({"role": "assistant", "content": ai_text})
            # 텔레그램 메시지 길이 제한 (4096)
            if len(ai_text) > 4000:
                ai_text = ai_text[:4000] + "..."
            await update.message.reply_text(ai_text)
        else:
            await update.message.reply_text("응답을 생성하지 못했습니다.")

    except req.ConnectionError:
        await update.message.reply_text("Ollama 서버에 연결할 수 없습니다. ollama serve 실행 중인지 확인하세요.")
    except Exception as e:
        await update.message.reply_text(f"AI 오류: {e}")


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN이 설정되지 않았습니다.")
        return

    app = Application.builder().token(TOKEN).build()

    # 명령어 핸들러
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("portfolio", cmd_portfolio))
    app.add_handler(CommandHandler("analyze", cmd_analyze))
    app.add_handler(CommandHandler("proposals", cmd_proposals))
    app.add_handler(CommandHandler("killswitch", cmd_killswitch))
    app.add_handler(CommandHandler("kill_on", cmd_kill_on))
    app.add_handler(CommandHandler("kill_off", cmd_kill_off))
    app.add_handler(CommandHandler("backtest", cmd_backtest))
    app.add_handler(CommandHandler("help", cmd_help))

    # 일반 메시지 핸들러
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("[BOT] Telegram bot started: @honamthesun_bot")
    print("[BOT] Press Ctrl+C to stop")
    app.run_polling()


if __name__ == "__main__":
    main()
