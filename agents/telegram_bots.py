"""에이전트별 텔레그램 봇. 각 에이전트와 개별 대화 가능."""

import io
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

from pathlib import Path
for line in Path(__file__).parent.parent.joinpath(".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from agents.data_agent import create_data_agent
from agents.analyst_agent import create_analyst_agent
from agents.risk_agent import create_risk_agent
from agents.execution_agent import create_execution_agent
from agents.report_agent import create_report_agent

log = logging.getLogger(__name__)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ALLOWED_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID", "0"))

# 에이전트 인스턴스 (채팅별)
_agents = {}
_active_agent = {}  # chat_id -> agent_name


def _get_agents(chat_id: int) -> dict:
    if chat_id not in _agents:
        _agents[chat_id] = {
            "data": create_data_agent(),
            "analyst": create_analyst_agent(),
            "risk": create_risk_agent(),
            "execution": create_execution_agent(),
            "report": create_report_agent(),
        }
    return _agents[chat_id]


def _auth(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        if ALLOWED_CHAT_ID and chat_id != ALLOWED_CHAT_ID:
            await update.effective_message.reply_text("권한 없음.")
            return
        return await func(update, context)
    return wrapper


@_auth
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📊 데이터 에이전트", callback_data="agent_data")],
        [InlineKeyboardButton("🧠 분석 에이전트", callback_data="agent_analyst")],
        [InlineKeyboardButton("🛡 리스크 에이전트", callback_data="agent_risk")],
        [InlineKeyboardButton("⚡ 실행 에이전트", callback_data="agent_execution")],
        [InlineKeyboardButton("📋 리포트 에이전트", callback_data="agent_report")],
    ]
    await update.message.reply_text(
        "🤖 *AI 투자 에이전틱 시스템*\n\n"
        "대화할 에이전트를 선택하세요:\n\n"
        "📊 *데이터* — 시세, 지표, 재무 조회\n"
        "🧠 *분석* — 시장 해석, 매매 판단\n"
        "🛡 *리스크* — 위험 검증, Kill Switch\n"
        "⚡ *실행* — 주문 실행, 잔고 확인\n"
        "📋 *리포트* — 성과 분석, 거래 내역\n\n"
        "/switch — 에이전트 전환\n"
        "/who — 현재 에이전트 확인\n"
        "/reset — 대화 초기화",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


@_auth
async def handle_agent_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id

    agent_map = {
        "agent_data": ("data", "📊 데이터 에이전트"),
        "agent_analyst": ("analyst", "🧠 분석 에이전트"),
        "agent_risk": ("risk", "🛡 리스크 에이전트"),
        "agent_execution": ("execution", "⚡ 실행 에이전트"),
        "agent_report": ("report", "📋 리포트 에이전트"),
    }

    key, name = agent_map.get(query.data, ("data", "데이터 에이전트"))
    _active_agent[chat_id] = key
    _get_agents(chat_id)  # 초기화

    await query.edit_message_text(
        f"{name}와 연결되었습니다.\n\n"
        f"자유롭게 대화하세요. 에이전트가 도구를 사용해 답합니다.\n"
        f"/switch 로 다른 에이전트로 전환 가능."
    )


@_auth
async def cmd_switch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cmd_start(update, context)


@_auth
async def cmd_who(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    agent_key = _active_agent.get(chat_id)
    if agent_key:
        agents = _get_agents(chat_id)
        agent = agents[agent_key]
        await update.message.reply_text(
            f"현재 에이전트: *{agent.name}*\n메모리: {len(agent.memory)}턴",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text("에이전트 미선택. /start 로 선택하세요.")


@_auth
async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    agent_key = _active_agent.get(chat_id)
    if agent_key:
        agents = _get_agents(chat_id)
        agents[agent_key].clear_memory()
        await update.message.reply_text("대화 초기화 완료.")
    else:
        await update.message.reply_text("에이전트 미선택.")


@_auth
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.message.text.strip()

    agent_key = _active_agent.get(chat_id)
    if not agent_key:
        await update.message.reply_text("에이전트를 먼저 선택하세요. /start")
        return

    agents = _get_agents(chat_id)
    agent = agents[agent_key]

    # "생각 중" 표시
    thinking_msg = await update.message.reply_text(f"💭 {agent.name} 생각 중...")

    try:
        # 에이전트 실행 (도구 호출 포함, 시간 걸릴 수 있음)
        response = agent.run(text)

        # 응답 길이 제한
        if len(response) > 4000:
            response = response[:4000] + "..."

        await thinking_msg.edit_text(response)

    except Exception as e:
        await thinking_msg.edit_text(f"에러: {e}")


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN 미설정")
        return

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("switch", cmd_switch))
    app.add_handler(CommandHandler("who", cmd_who))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CallbackQueryHandler(handle_agent_select, pattern="^agent_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("[BOT] Agentic Investment System started")
    print("[BOT] @honamthesun_bot")
    app.run_polling()


if __name__ == "__main__":
    main()
