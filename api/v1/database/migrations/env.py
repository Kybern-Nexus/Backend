from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll  # noqa: F401
from api.infrastructure.payluk_commission_models import PaylukCommissionObservation, PaylukCommissionPoll  # noqa: F401
from api.infrastructure.payluk_order_models import PaylukOrderBinding  # noqa: F401
from api.modules.buyer_wallet.models import WalletRefund, WalletCredit, WalletBank, WalletWithdrawal, WalletObservation  # noqa: F401
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank, PaylukSellerBankAudit, PaylukSellerProfileConsent, PaylukBankDirectory  # noqa: F401
from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from api.v1.database.db import Base
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake  # noqa: F401
from api.infrastructure.payluk_execution_models import PaylukVerification, PaylukAPIBudget  # noqa: F401

# Import all models here so Alembic can detect them
from api.v1.app.user.models.user_model import User
from api.v1.app.user.models.anonymous_user import AnonymousSession
from api.v1.app.admin.models.admin_model import User as AdminUser
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.models.product_model import Product
from api.v1.app.store.models.category_model import Category
from api.v1.app.store.models.product_image_model import ProductImage
from api.v1.app.cart.models.negotiation_model import Negotiation, NegotiationBid
from api.v1.app.cart.models.order_model import Order
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.notifications.preferences import NotificationPreferences  # noqa: F401
from api.v1.app.notifications.push import PushSubscription  # noqa: F401
from api.modules.notifications.models import EmailDelivery, PushDelivery, RecoveryAudit  # noqa: F401
from api.v1.app.payment.models.transaction_model import Transaction
from api.v1.app.payment.models.wallet_model import Wallet, WalletTransaction

from api.modules.conversations.models import Conversation, PolicyVersion, NegotiationSession, ConversationMessage, ContextFact, SellerReview
from api.modules.search.models import SearchState, SearchGeneration
from api.modules.media.models import MediaAsset
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit, StockMovement
from api.infrastructure.identity.models import BrowserSession, RefreshCredential
from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt, WorkReplayAudit, PersistedDeadline

from api.v1.utils.config import settings
from alembic import context

# Alembic Config object
config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Set the target metadata for Alembic
from api.modules.offers.models import Offer, Agreement
from api.modules.dialogue.models import Invocation, Turn

from api.modules.commerce.models import Cart as MarketplaceCart

from api.modules.discovery.models import DiscoveryPreferences, DiscoverySignal

from api.modules.commerce.benefit_models import WaitlistEntry, MerchantActivation, BenefitLink
from api.modules.commerce.rebate_models import CommissionRebate  # noqa: F401

from api.modules.commerce.financial_models import CheckoutFinancialTerms  # noqa: F401 - register metadata

from api.modules.commerce.promotion_models import PromotionSettings  # noqa: F401

from api.modules.commerce.order_models import CheckoutOrder  # noqa: F401

from api.modules.commerce.reservation_models import StockReservation, StockReservationEvent  # noqa: F401

from api.modules.commerce.payment_models import OrderAgreement, PaymentAttempt, PaymentReceipt, StockAllocation, PaymentRecovery  # noqa: F401

from api.modules.commerce.ledger_models import LedgerJournal, LedgerItem, LedgerEntry, LedgerReconciliation  # noqa: F401

from api.modules.commerce.shipment_models import OrderFulfilment, FulfilmentItem, FulfilmentEvent, FulfilmentControl, LifecycleEvent  # noqa: F401

target_metadata = Base.metadata


# Database URL from settings
def get_url():
    return settings.DATABASE_URL


# Database connection configuration
def run_migrations_offline():
    context.configure(url=get_url(), target_metadata=target_metadata, literal_binds=True)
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

from api.modules.commerce.receipt_models import ReceiptConfirmation, ReceiptItem, ReleaseReview  # noqa: F401
from api.modules.commerce.cancellation_models import RequestCancellation, CancellationItem, CancellationDecision  # noqa: F401
from api.modules.commerce.dispute_models import DisputeCase, DisputeItem, DisputeEntry  # noqa: F401
from api.modules.commerce.retention_models import RetentionProposal, RetentionAcceptance  # noqa: F401

from api.modules.commerce.payout_models import EligibilityAttestation, PayoutRequest, PayoutAllocation, PayoutReceipt, PayoutConflict  # noqa: F401

from api.modules.commerce.execution_models import PayoutDispatch, ItemRelease, ItemReleaseReceipt  # noqa: F401

from api.modules.commerce.orchestration_models import ReleaseIntent, ReleaseResponse, FinanceCase, FinanceCaseEvent, PayoutStatementAudit  # noqa: F401

from api.modules.commerce.evidence_models import DisputeEvidence  # noqa: F401

from api.modules.commerce.resolution_models import ResolutionProposal, ResolutionAcceptance  # noqa: F401

from api.modules.commerce.human_models import DisputeHumanEvent  # noqa: F401

from api.modules.commerce.packing_models import PackingScope  # noqa: F401

from api.modules.commerce.return_models import ReturnEvent  # noqa: F401

from api.modules.commerce.after_sales_models import ReturnPolicyVersion, RefundBank, RefundOperation, RefundReceipt, AfterSaleSettlement, NetReleaseBasis, RefundStockOutcome, RefundPreparation, RefundSupplement  # noqa: F401

from api.modules.commerce.after_sales_models import ReturnCompletion  # noqa: F401

from api.modules.commerce.after_sales_models import RefundReview  # noqa: F401

from api.infrastructure.payluk_session_models import PaylukSessionDispatch  # noqa: F401

from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch  # noqa: F401

from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint, PaylukCaptureRead  # noqa: F401

from api.modules.commerce.refund_fee_models import CommissionCollection, RefundFeeConsent  # noqa: F401

from api.modules.commerce.store_credit_models import StoreCredit, StoreCreditUse, StoreCreditEvent  # noqa: F401
