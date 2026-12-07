from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from api.infrastructure.payluk_commission_models import (  # noqa: F401
    PaylukCommissionObservation,
    PaylukCommissionPoll,
)
from api.infrastructure.payluk_execution_models import (  # noqa: F401
    PaylukAPIBudget,
    PaylukVerification,
)
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake  # noqa: F401
from api.infrastructure.payluk_order_models import PaylukOrderBinding  # noqa: F401
from api.infrastructure.payluk_seller_bank_models import (  # noqa: F401
    PaylukBankDirectory,
    PaylukSellerBank,
    PaylukSellerBankAudit,
    PaylukSellerProfileConsent,
)
from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll  # noqa: F401
from api.modules.buyer_wallet.models import (  # noqa: F401
    WalletBank,
    WalletCredit,
    WalletObservation,
    WalletRefund,
    WalletWithdrawal,
)
from api.modules.notifications.models import EmailDelivery, PushDelivery, RecoveryAudit  # noqa: F401
from api.v1.app.notifications.preferences import NotificationPreferences  # noqa: F401
from api.v1.app.notifications.push import PushSubscription  # noqa: F401

# Import all models here so Alembic can detect them
from api.v1.database.db import Base
from api.v1.utils.config import settings

# Alembic Config object
config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Set the target metadata for Alembic


from api.modules.admin.commands import AdminCommand  # noqa: F401
from api.modules.commerce.financial_models import CheckoutFinancialTerms  # noqa: F401 - register metadata
from api.modules.commerce.ledger_models import (  # noqa: F401
    LedgerEntry,
    LedgerItem,
    LedgerJournal,
    LedgerReconciliation,
)
from api.modules.commerce.order_models import CheckoutOrder  # noqa: F401
from api.modules.commerce.payment_models import (  # noqa: F401
    OrderAgreement,
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
    StockAllocation,
)
from api.modules.commerce.promotion_models import PromotionSettings  # noqa: F401
from api.modules.commerce.rebate_models import CommissionRebate  # noqa: F401
from api.modules.commerce.reservation_models import (  # noqa: F401
    StockReservation,
    StockReservationEvent,
)
from api.modules.commerce.shipment_models import (  # noqa: F401
    FulfilmentControl,
    FulfilmentEvent,
    FulfilmentItem,
    LifecycleEvent,
    OrderFulfilment,
)

target_metadata = Base.metadata


# Database URL from settings
def get_url():
    return settings.DATABASE_URL


# Database connection configuration
def run_migrations_offline():
    context.configure(
        url=get_url(), target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        {"sqlalchemy.url": get_url()},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

from api.infrastructure.payluk_capture_models import (  # noqa: F401
    PaylukCaptureCheckpoint,
    PaylukCaptureRead,
)
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch  # noqa: F401
from api.infrastructure.payluk_session_models import PaylukSessionDispatch  # noqa: F401
from api.modules.commerce.after_sales_models import (  # noqa: F401
    AfterSaleSettlement,
    NetReleaseBasis,
    RefundBank,
    RefundOperation,
    RefundPreparation,
    RefundReceipt,
    RefundReview,  # noqa: F401
    RefundStockOutcome,
    RefundSupplement,
    ReturnCompletion,  # noqa: F401
    ReturnPolicyVersion,
)
from api.modules.commerce.cancellation_models import (  # noqa: F401
    CancellationDecision,
    CancellationItem,
    RequestCancellation,
)
from api.modules.commerce.dispute_models import DisputeCase, DisputeEntry, DisputeItem  # noqa: F401
from api.modules.commerce.evidence_models import DisputeEvidence  # noqa: F401
from api.modules.commerce.execution_models import (  # noqa: F401
    ItemRelease,
    ItemReleaseReceipt,
    PayoutDispatch,
)
from api.modules.commerce.human_models import DisputeHumanEvent  # noqa: F401
from api.modules.commerce.orchestration_models import (  # noqa: F401
    FinanceCase,
    FinanceCaseEvent,
    PayoutStatementAudit,
    ReleaseIntent,
    ReleaseResponse,
)
from api.modules.commerce.packing_models import PackingScope  # noqa: F401
from api.modules.commerce.payout_models import (  # noqa: F401
    EligibilityAttestation,
    PayoutAllocation,
    PayoutConflict,
    PayoutReceipt,
    PayoutRequest,
)
from api.modules.commerce.receipt_models import (  # noqa: F401
    ReceiptConfirmation,
    ReceiptItem,
    ReleaseReview,
)
from api.modules.commerce.refund_fee_models import (  # noqa: F401
    CommissionCollection,
    RefundFeeConsent,
)
from api.modules.commerce.resolution_models import (  # noqa: F401
    ResolutionAcceptance,
    ResolutionProposal,
)
from api.modules.commerce.retention_models import RetentionAcceptance, RetentionProposal  # noqa: F401
from api.modules.commerce.return_models import ReturnEvent  # noqa: F401
from api.modules.commerce.store_credit_models import (  # noqa: F401
    StoreCredit,
    StoreCreditEvent,
    StoreCreditUse,
)
