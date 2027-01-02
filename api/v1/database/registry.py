"""Explicit ORM registration for non-HTTP processes; no app startup or provider I/O."""
# ruff: noqa: F401

from api.infrastructure.identity.models import (
    BrowserSession,
    IdentityCart,
    OAuthIdentity,
    RefreshCredential,
    SecurityAction,
)
from api.infrastructure.jobs.models import (
    InboxReceipt,
    OutboxEvent,
    PersistedDeadline,
    WorkReplayAudit,
)
from api.infrastructure.payluk_execution_models import (
    PaylukAPIBudget,
    PaylukVerification,
)
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.modules.admin.models import AdminSession, AdminUser  # noqa: F401
from api.modules.notifications.mobile_push import MobilePushDevice  # noqa: F401
from api.modules.shipping.local_dispatch_models import (  # noqa: F401
    ShippingLocalPartner,
    ShippingRiderLink,
)
from api.modules.catalog.models import (
    CatalogProduct,
    CatalogUnit,
    CatalogVariant,
    StockMovement,
)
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
from api.modules.commerce.benefit_models import MerchantActivation, WaitlistEntry
from api.modules.commerce.cancellation_models import (
    CancellationDecision,
    CancellationItem,
    RequestCancellation,
)
from api.modules.commerce.dispute_models import DisputeCase, DisputeEntry, DisputeItem
from api.modules.commerce.evidence_models import DisputeEvidence  # noqa: F401
from api.modules.commerce.execution_models import (  # noqa: F401
    ItemRelease,
    ItemReleaseReceipt,
    PayoutDispatch,
)
from api.modules.commerce.financial_models import CheckoutFinancialTerms
from api.modules.commerce.human_models import DisputeHumanEvent  # noqa: F401
from api.modules.commerce.ledger_models import (  # noqa: F401
    LedgerEntry,
    LedgerItem,
    LedgerJournal,
    LedgerReconciliation,
)
from api.modules.commerce.models import Cart as MarketplaceCart
from api.modules.commerce.orchestration_models import (  # noqa: F401
    FinanceCase,
    FinanceCaseEvent,
    PayoutStatementAudit,
    ReleaseIntent,
    ReleaseResponse,
)
from api.modules.commerce.order_models import CheckoutOrder  # noqa: F401
from api.modules.commerce.packing_models import PackingScope  # noqa: F401
from api.modules.commerce.payment_models import (  # noqa: F401
    OrderAgreement,
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
    StockAllocation,
)
from api.modules.commerce.payout_models import (  # noqa: F401
    EligibilityAttestation,
    PayoutAllocation,
    PayoutConflict,
    PayoutReceipt,
    PayoutRequest,
)
from api.modules.commerce.promotion_models import PromotionSettings  # noqa: F401
from api.modules.commerce.receipt_models import (  # noqa: F401
    ReceiptConfirmation,
    ReceiptItem,
    ReleaseReview,
)
from api.modules.commerce.reservation_models import (  # noqa: F401
    StockReservation,
    StockReservationEvent,
)
from api.modules.commerce.resolution_models import (  # noqa: F401
    ResolutionAcceptance,
    ResolutionProposal,
)
from api.modules.commerce.retention_models import RetentionAcceptance, RetentionProposal
from api.modules.commerce.return_models import ReturnEvent  # noqa: F401
from api.modules.commerce.shipment_models import (  # noqa: F401
    FulfilmentControl,
    FulfilmentEvent,
    FulfilmentItem,
    LifecycleEvent,
    OrderFulfilment,
)
from api.modules.conversations.models import (
    ContextFact,
    Conversation,
    ConversationClaim,
    ConversationMessage,
    ConversationParticipant,
    ConversationRead,
    NegotiationSession,
    PolicyVersion,
    SellerReview,
)
from api.modules.dialogue.models import Invocation, Turn
from api.modules.discovery.models import DiscoveryPreferences, DiscoverySignal
from api.modules.engagement.models import ProductEngagement  # noqa: F401
from api.modules.engagement.review_models import (  # noqa: F401
    Review,
    ReviewComment,
    ReviewModeration,  # noqa: F401
    ReviewPhoto,  # noqa: F401
    ReviewReport,
)
from api.modules.media.models import MediaAsset

# Atomic append-only domain notification bridge, shared by API and workers.
from api.modules.notifications.activity import (
    register as register_notification_activity,
)
from api.modules.notifications.models import EmailDelivery, PushDelivery, RecoveryAudit  # noqa: F401
from api.modules.offers.models import Agreement, Offer
from api.modules.pricepal.comparison_models import CatalogEquivalenceReview
from api.modules.pricepal.models import DecisionRecord
from api.modules.search.models import SearchGeneration, SearchState
from api.modules.support.models import (  # noqa: F401
    StaffAssignment,
    StaffAudit,
    StaffCommand,  # noqa: F401
    StaffElevation,
    StaffGrant,
    StaffWork,  # noqa: F401
)
from api.v1.app.cart.models.negotiation_model import Negotiation, NegotiationBid
from api.v1.app.cart.models.order_model import Order
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.notifications.preferences import NotificationPreferences  # noqa: F401
from api.v1.app.notifications.push import PushSubscription  # noqa: F401
from api.v1.app.payment.models.transaction_model import Transaction
from api.v1.app.payment.models.wallet_model import Wallet, WalletTransaction
from api.v1.app.store.models.category_model import Category
from api.v1.app.store.models.product_image_model import ProductImage
from api.v1.app.store.models.product_model import Product
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.anonymous_user import AnonymousSession
from api.v1.app.user.models.user_model import User

register_notification_activity()

from api.infrastructure.payluk_capture_models import (  # noqa: F401
    PaylukCaptureApplication,
    PaylukCaptureCheckpoint,
    PaylukCaptureRead,
)
from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout  # noqa: F401
from api.infrastructure.payluk_commission_models import (  # noqa: F401
    PaylukCommissionObservation,
    PaylukCommissionPoll,
)
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch  # noqa: F401
from api.infrastructure.payluk_order_models import PaylukOrderBinding  # noqa: F401
from api.infrastructure.payluk_payout_quote_models import PaylukPayoutQuote  # noqa: F401
from api.infrastructure.payluk_review_models import PaylukReverificationAudit  # noqa: F401
from api.infrastructure.payluk_seller_bank_models import (  # noqa: F401
    PaylukBankDirectory,
    PaylukSellerBank,
    PaylukSellerBankAudit,
)
from api.infrastructure.payluk_session_models import PaylukSessionDispatch  # noqa: F401
from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll  # noqa: F401
from api.modules.admin.commands import AdminCommand  # noqa: F401
from api.modules.buyer_wallet.funding_models import FundingObservation, RefundFunding  # noqa: F401
from api.modules.buyer_wallet.models import (  # noqa: F401
    WalletBank,
    WalletCredit,
    WalletRefund,
    WalletWithdrawal,
)
from api.modules.commerce.benefit_models import BenefitLink  # noqa: F401
from api.modules.commerce.rebate_models import CommissionRebate  # noqa: F401
from api.modules.commerce.refund_fee_models import (  # noqa: F401
    CommissionCollection,
    RefundFeeConsent,
)
from api.modules.commerce.store_credit_models import (  # noqa: F401
    StoreCredit,
    StoreCreditEvent,
    StoreCreditUse,
)
from api.modules.shipping.models import (  # noqa: F401  # noqa: F401  # noqa: F401
    ShippingBooking,
    ShippingBookingRead,
    ShippingBudget,
    ShippingCancellation,  # noqa: F401
    ShippingOperation,
    ShippingStoreSettings,
    ShippingTrackingCursor,
    ShippingWebhookIntake,
)
from api.modules.mobile_auth.models import MobileSession, MobileRefreshCredential  # noqa: F401
