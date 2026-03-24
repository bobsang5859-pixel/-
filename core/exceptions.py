"""커스텀 예외 클래스."""


class InvestmentSystemError(Exception):
    """시스템 기본 예외."""


class DataCollectionError(InvestmentSystemError):
    """데이터 수집 실패."""


class InsufficientDataError(InvestmentSystemError):
    """데이터 부족 (최소 120일 미만)."""


class IndicatorCalculationError(InvestmentSystemError):
    """기술 지표 계산 실패."""


class AIServiceError(InvestmentSystemError):
    """Claude API 호출 실패."""


class AIResponseParsingError(AIServiceError):
    """AI 응답 JSON 파싱 실패."""


class AISchemaValidationError(AIServiceError):
    """AI 응답이 Pydantic 스키마에 맞지 않음."""


class RiskGateError(InvestmentSystemError):
    """리스크 게이트 내부 오류."""


class BrokerError(InvestmentSystemError):
    """증권사 API 오류."""


class OrderExecutionError(BrokerError):
    """주문 실행 실패."""


class DuplicateOrderError(BrokerError):
    """중복 주문 시도."""


class KillSwitchActivatedError(InvestmentSystemError):
    """Kill Switch 발동."""
