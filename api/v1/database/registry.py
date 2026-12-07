"""Explicit ORM registration for non-HTTP processes; no app startup or provider I/O."""
# ruff: noqa: F401

from api.v1.app.user.models.user_model import User
from api.v1.app.user.models.anonymous_user import AnonymousSession
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.models.product_model import Product
from api.v1.app.store.models.product_image_model import ProductImage
from api.v1.app.store.models.category_model import Category
from api.v1.app.cart.models.negotiation_model import Negotiation, NegotiationBid
from api.v1.app.cart.models.order_model import Order
from api.v1.app.notifications.notification_model import Notification
from api.v1.app.payment.models.transaction_model import Transaction
from api.v1.app.payment.models.wallet_model import Wallet, WalletTransaction
from api.infrastructure.jobs.models import (
    OutboxEvent,
    InboxReceipt,
    WorkReplayAudit,
    PersistedDeadline,
)
from api.infrastructure.identity.models import (
    BrowserSession,
    RefreshCredential,
    IdentityCart,
    OAuthIdentity,
    SecurityAction,
)
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.infrastructure.payluk_execution_models import PaylukVerification, PaylukAPIBudget
from api.modules.catalog.models import (
    CatalogProduct,
    CatalogVariant,
    CatalogUnit,
    StockMovement,
)
from api.modules.search.models import SearchState, SearchGeneration
from api.modules.media.models import MediaAsset
from api.modules.conversations.models import (
    Conversation,
    ConversationParticipant,
    ConversationClaim,
    PolicyVersion,
    NegotiationSession,
    ConversationMessage,
    ContextFact,
    SellerReview,
    ConversationRead,
)
from api.modules.pricepal.models import DecisionRecord
from api.modules.offers.models import Offer, Agreement
from api.modules.commerce.cancellation_models import RequestCancellation, CancellationItem, CancellationDecision
from api.modules.commerce.dispute_models import DisputeCase, DisputeItem, DisputeEntry
from api.modules.commerce.retention_models import RetentionProposal, RetentionAcceptance
from api.modules.dialogue.models import Invocation, Turn

from api.modules.commerce.models import Cart as MarketplaceCart

from api.modules.pricepal.comparison_models import CatalogEquivalenceReview

from api.modules.discovery.models import DiscoveryPreferences, DiscoverySignal

from api.modules.commerce.benefit_models import WaitlistEntry, MerchantActivation

from api.modules.commerce.financial_models import CheckoutFinancialTerms

from api.modules.commerce.promotion_models import PromotionSettings  # noqa: F401

from api.modules.commerce.order_models import CheckoutOrder  # noqa: F401

from api.modules.commerce.reservation_models import StockReservation, StockReservationEvent  # noqa: F401

from api.modules.commerce.payment_models import OrderAgreement, PaymentAttempt, PaymentReceipt, StockAllocation, PaymentRecovery  # noqa: F401

from api.modules.commerce.ledger_models import LedgerJournal, LedgerItem, LedgerEntry, LedgerReconciliation  # noqa: F401

from api.modules.commerce.shipment_models import OrderFulfilment, FulfilmentItem, FulfilmentEvent, FulfilmentControl, LifecycleEvent  # noqa: F401

from api.modules.commerce.receipt_models import ReceiptConfirmation, ReceiptItem, ReleaseReview  # noqa: F401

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

from api.modules.engagement.models import ProductEngagement  # noqa: F401
from api.modules.engagement.review_models import Review, ReviewComment, ReviewReport  # noqa: F401
from api.modules.engagement.review_models import ReviewModeration  # noqa: F401
from api.modules.engagement.review_models import ReviewPhoto  # noqa: F401

from api.modules.admin.models import AdminUser, AdminSession  # noqa: F401
from api.modules.support.models import StaffGrant, StaffElevation, StaffAssignment, StaffAudit  # noqa: F401
from api.modules.support.models import StaffWork  # noqa: F401
from api.modules.support.models import StaffCommand  # noqa: F401

from api.v1.app.notifications.preferences import NotificationPreferences  # noqa: F401
from api.v1.app.notifications.push import PushSubscription  # noqa: F401
from api.modules.notifications.models import EmailDelivery, PushDelivery, RecoveryAudit  # noqa: F401

# Atomic append-only domain notification bridge, shared by API and workers.
from api.modules.notifications.activity import register as register_notification_activity
register_notification_activity()

from api.infrastructure.payluk_order_models import PaylukOrderBinding  # noqa: F401

from api.infrastructure.payluk_session_models import PaylukSessionDispatch  # noqa: F401

from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch  # noqa: F401

from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint, PaylukCaptureRead, PaylukCaptureApplication  # noqa: F401

from api.infrastructure.payluk_review_models import PaylukReverificationAudit  # noqa: F401

from api.infrastructure.payluk_settlement_poll_models import PaylukSettlementPoll  # noqa: F401
from api.modules.buyer_wallet.models import WalletRefund, WalletCredit, WalletBank, WalletWithdrawal  # noqa: F401
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank, PaylukSellerBankAudit, PaylukBankDirectory  # noqa: F401
from api.infrastructure.payluk_payout_quote_models import PaylukPayoutQuote  # noqa: F401

from api.modules.commerce.refund_fee_models import CommissionCollection, RefundFeeConsent  # noqa: F401

from api.modules.commerce.store_credit_models import StoreCredit, StoreCreditUse, StoreCreditEvent  # noqa: F401
from api.infrastructure.payluk_commission_models import PaylukCommissionObservation, PaylukCommissionPoll  # noqa: F401

from api.infrastructure.payluk_checkout_models import PaylukOrderCheckout  # noqa: F401

from api.modules.shipping.models import ShippingOperation, ShippingBudget  # noqa: F401

from api.modules.shipping.models import ShippingBooking, ShippingBookingRead  # noqa: F401

from api.modules.shipping.models import ShippingTrackingCursor, ShippingWebhookIntake  # noqa: F401
from api.modules.shipping.models import ShippingStoreSettings

from api.modules.buyer_wallet.funding_models import RefundFunding, FundingObservation  # noqa: F401

from api.modules.shipping.models import ShippingCancellation  # noqa: F401

from api.modules.commerce.benefit_models import BenefitLink  # noqa: F401
from api.modules.commerce.rebate_models import CommissionRebate  # noqa: F401
