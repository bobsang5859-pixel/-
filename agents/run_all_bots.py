"""모든 에이전트 봇을 동시에 실행한다."""

import asyncio
import io
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.environ.setdefault("CURL_CA_BUNDLE", r"C:\ProgramData\cacert.pem")

# .env 로드
for line in Path(__file__).parent.parent.joinpath(".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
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

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger(__name__)

ALLOWED_CHAT_ID = int(os.getenv("TELEGRAM_CHAT_ID", "0"))

# 봇 토큰 매핑
BOT_CONFIGS = {
    "orchestrator": {
        "token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "name": "오케스트레이터",
        "emoji": "🎯",
        "create_agent": None,  # 특별 처리
    },
    "data": {
        "token": "8333682741:AAGAdNOvl7pgBH776OoLXxD-AH3MFm6m6tw",
        "name": "데이터 에이전트",
        "emoji": "📊",
        "create_agent": create_data_agent,
    },
    "analyst": {
        "token": "8569646689:AAG8oHfAfb5y7DlSDNvPBWR79Wt2Tjoc6l0",
        "name": "분석 에이전트",
        "emoji": "🧠",
        "create_agent": create_analyst_agent,
    },
    "risk": {
        "token": "8647319797:AAHJVNB2gp0AgQ7CPyczrnyJNM71QitqyUc",
        "name": "리스크 에이전트",
        "emoji": "🛡",
        "create_agent": create_risk_agent,
    },
    "execution": {
        "token": "8702695158:AAFIbHyKsaBm3gwhN2nUxfGC9me46YllZIc",
        "name": "실행 에이전트",
        "emoji": "⚡",
        "create_agent": create_execution_agent,
    },
}

# 에이전트 인스턴스 캐시 (chat_id별)
_agents_cache: dict[str, dict[int, object]] = {}


def _get_agent(bot_key: str, chat_id: int):
    if bot_key not in _agents_cache:
        _agents_cache[bot_key] = {}
    if chat_id not in _agents_cache[bot_key]:
        creator = BOT_CONFIGS[bot_key]["create_agent"]
        if creator:
            _agents_cache[bot_key][chat_id] = creator()
    return _agents_cache[bot_key].get(chat_id)


def _auth(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if ALLOWED_CHAT_ID and update.effective_chat.id != ALLOWED_CHAT_ID:
            await update.effective_message.reply_text("권한 없음.")
            return
        return await func(update, context)
    return wrapper


def make_agent_handlers(bot_key: str):
    """각 에이전트 봇의 핸들러를 생성한다."""
    config = BOT_CONFIGS[bot_key]

    @_auth
    async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        agent = _get_agent(bot_key, update.effective_chat.id)
        tools_desc = ""
        if agent and agent.tools:
            tools_desc = "\n".join(f"  • {t.name}: {t.description}" for t in agent.tools)
            tools_desc = f"\n\n사용 가능한 도구:\n{tools_desc}"

        await update.message.reply_text(
            f"{config['emoji']} *{config['name']}*\n"
            f"자유롭게 대화하세요. 도구를 사용해 답합니다."
            f"{tools_desc}\n\n"
            f"/reset — 대화 초기화",
                    )

    @_auth
    async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
        agent = _get_agent(bot_key, update.effective_chat.id)
        if agent:
            agent.clear_memory()
        await update.message.reply_text("대화 초기화 완료.")

    @_auth
    async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        text = update.message.text.strip()
        agent = _get_agent(bot_key, chat_id)

        if not agent:
            await update.message.reply_text("에이전트 초기화 실패.")
            return

        thinking = await update.message.reply_text(f"{config['name']} 생각 중...")

        try:
            response = agent.run(text)
            if not response:
                response = "[응답 없음]"
            # 특수문자 이스케이프 (마크다운 충돌 방지)
            if len(response) > 4000:
                response = response[:4000] + "..."
            await thinking.edit_text(response)
        except Exception as e:
            try:
                await thinking.edit_text(f"에러 발생: {str(e)[:200]}")
            except Exception:
                pass

    return cmd_start, cmd_reset, handle_message


def make_orchestrator_handlers():
    """오케스트레이터 봇 핸들러. 다른 에이전트 봇들을 안내한다."""

    @_auth
    async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "🎯 *AI 투자 에이전틱 시스템*\n\n"
            "각 에이전트 봇과 직접 대화하세요:\n\n"
            "📊 *데이터 에이전트* — 시세/지표/재무 조회\n"
            "🧠 *분석 에이전트* — 시장 해석, 매매 판단\n"
            "🛡 *리스크 에이전트* — 위험 검증, Kill Switch\n"
            "⚡ *실행 에이전트* — 주문 실행, 잔고 확인\n\n"
            "/status — 전체 시스템 상태\n"
            "/analyze — 전체 종목 분석 실행",
                    )

    @_auth
    async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
        from risk.kill_switch import KillSwitch
        ks = KillSwitch()
        ks_status = "🚨 활성" if ks.is_active() else "✅ 정상"
        ai_mode = "Ollama gemma3:12b"

        await update.message.reply_text(
            f"🎯 *시스템 상태*\n\n"
            f"Kill Switch: {ks_status}\n"
            f"AI: {ai_mode}\n"
            f"에이전트: 5개 가동 중",
                    )

    @_auth
    async def cmd_analyze(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("전체 분석 시작... (1~2분 소요)")
        try:
            import yaml
            from pathlib import Path
            from data.collector import DataCollector
            from data.indicators import TechnicalEngine
            from ai.market_interpreter import MarketInterpreter
            from core.models import MarketType

            watchlist_path = Path(__file__).parent.parent / "config" / "watchlist.yaml"
            with open(watchlist_path, encoding="utf-8") as f:
                wl = yaml.safe_load(f)

            collector = DataCollector()
            engine = TechnicalEngine()
            interpreter = MarketInterpreter()

            lines = ["[분석 결과]\n"]
            for stock in wl.get("us_stocks", [])[:6]:
                ticker = stock["ticker"]
                name = stock["name"]
                try:
                    df = collector.get_price_history(ticker, MarketType.US, days=200)
                    ind = engine.calculate(ticker, MarketType.US, df)
                    result = interpreter.interpret(ind)

                    from core.models import AIProposal
                    if isinstance(result, AIProposal):
                        emoji = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}.get(result.direction.value, "⚪")
                        lines.append(
                            f"{emoji} {ticker} ({name}): {result.direction.value} "
                            f"({result.confidence:.0%})\n"
                            f"   RSI:{ind.rsi_14:.0f} 추세:{ind.trend_short}"
                        )
                    else:
                        lines.append(f"❌ {ticker}: 분석 실패")
                except Exception as e:
                    lines.append(f"❌ {ticker}: {str(e)[:50]}")

            await update.message.reply_text("\n".join(lines))
        except Exception as e:
            await update.message.reply_text(f"분석 실패: {e}")

    @_auth
    async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "이 봇은 오케스트레이터입니다.\n"
            "각 에이전트 봇에서 대화하세요.\n\n"
            "/start 로 에이전트 목록 확인"
        )

    return cmd_start, cmd_status, cmd_analyze, handle_message


async def run_all():
    """모든 봇을 동시에 실행."""
    apps = []

    # 오케스트레이터
    orch_token = BOT_CONFIGS["orchestrator"]["token"]
    if orch_token:
        app = Application.builder().token(orch_token).build()
        start, status, analyze, msg = make_orchestrator_handlers()
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("status", status))
        app.add_handler(CommandHandler("analyze", analyze))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, msg))
        apps.append(("orchestrator", app))
        print(f"  🎯 오케스트레이터 봇 준비")

    # 에이전트 봇들
    for key in ["data", "analyst", "risk", "execution"]:
        config = BOT_CONFIGS[key]
        token = config["token"]
        if not token:
            continue

        app = Application.builder().token(token).build()
        start, reset, msg = make_agent_handlers(key)
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("reset", reset))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, msg))
        apps.append((key, app))
        print(f"  {config['emoji']} {config['name']} 봇 준비")

    print(f"\n[BOT] {len(apps)}개 봇 시작!")
    print("[BOT] Ctrl+C로 종료\n")

    # 모든 봇 동시 시작
    for name, app in apps:
        await app.initialize()
        await app.start()
        await app.updater.start_polling()

    # 무한 대기
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        for name, app in apps:
            await app.updater.stop()
            await app.stop()
            await app.shutdown()


def main():
    print("=" * 50)
    print("  AI 투자 에이전틱 시스템")
    print("  5개 봇 동시 실행")
    print("=" * 50)
    asyncio.run(run_all())


if __name__ == "__main__":
    main()
