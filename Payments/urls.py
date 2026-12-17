from django.urls import path
from .views import (
    AdminDateRangeInvoicesExcelDownloadView,
    AdminGSTConfigView,
    AdminInvoiceExportView,
    AdminInvoiceListView,
    AdminUserInvoicesExcelDownloadView,
    AdminLedgerListView,
    AdminRefundView,
    AdminExpireStalePaymentsView,
    CreatePaymentOrderView,
    InvoiceDetailView,
    InvoiceDownloadView,
    MyInvoicesListView,
    MyTransactionsListView,
    RazorpayWebhookView,
    TransactionDetailView,
    VerifyPaymentView,
    RazorpayCheckoutView,
    RazorpayCheckoutCallbackView,
)

urlpatterns = [
    # Gateway Order Lifecycle
    path("order/create/", CreatePaymentOrderView.as_view(), name="payment-order-create"),
    path("order/verify/", VerifyPaymentView.as_view(), name="payment-order-verify"),
    path("checkout/<str:order_id>/", RazorpayCheckoutView.as_view(), name="payment-checkout"),
    path("checkout/<str:order_id>/callback/", RazorpayCheckoutCallbackView.as_view(), name="payment-checkout-callback"),
    path("pay/<str:order_id>/", RazorpayCheckoutView.as_view(), name="payment-pay-short"),
    path("webhook/", RazorpayWebhookView.as_view(), name="payment-razorpay-webhook"),

    # User History & Invoices
    path("my-transactions/", MyTransactionsListView.as_view(), name="my-transactions-list"),
    path("transactions/<str:transaction_id>/", TransactionDetailView.as_view(), name="transaction-detail"),
    path("invoices/", MyInvoicesListView.as_view(), name="my-invoices-list"),
    path("my-invoices/", MyInvoicesListView.as_view(), name="my-invoices-list-alt"),
    path("invoice/<str:transaction_id>/", InvoiceDetailView.as_view(), name="invoice-detail"),
    path("invoice/<str:transaction_id>/download/", InvoiceDownloadView.as_view(), name="invoice-download"),

    # Admin Management
    path("gst-config/", AdminGSTConfigView.as_view(), name="gst-config-public"),
    path("admin/gst-config/", AdminGSTConfigView.as_view(), name="admin-gst-config"),
    path("admin/invoices/", AdminInvoiceListView.as_view(), name="admin-invoices-list"),
    path("admin/invoices/download/", AdminInvoiceExportView.as_view(), name="admin-invoices-export"),
    path("admin/invoices/download/excel/", AdminDateRangeInvoicesExcelDownloadView.as_view(), name="admin-invoices-excel-download"),
    path("admin/invoices/export-excel/", AdminDateRangeInvoicesExcelDownloadView.as_view(), name="admin-invoices-export-excel"),
    path("admin/invoices/excel/", AdminDateRangeInvoicesExcelDownloadView.as_view(), name="admin-invoices-excel"),
    path("admin/invoices/user/<str:user_id>/download/", AdminUserInvoicesExcelDownloadView.as_view(), name="admin-user-invoices-excel"),
    path("admin/users/<str:user_id>/invoices/download/", AdminUserInvoicesExcelDownloadView.as_view(), name="admin-user-invoices-excel-alt"),
    path("admin/ledger/", AdminLedgerListView.as_view(), name="admin-payment-ledger"),
    path("admin/refund/<str:transaction_id>/", AdminRefundView.as_view(), name="admin-refund-transaction"),
    path("admin/expire-stale/", AdminExpireStalePaymentsView.as_view(), name="admin-expire-stale-payments"),
]
