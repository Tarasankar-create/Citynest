from decimal import Decimal
from rest_framework import serializers
from .models import PaymentTransaction, PaymentPurpose, PaymentMethod, PaymentStatus


class CreatePaymentOrderSerializer(serializers.Serializer):
    purpose = serializers.CharField(required=False, default=PaymentPurpose.SUBSCRIPTION)
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    referenceId = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False, default=Decimal("0.00"))
    gst_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0.00"), max_value=Decimal("100.00"), required=False, allow_null=True)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    currency = serializers.CharField(max_length=3, required=False, default="INR")

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "referenceId" in mutable_data and not mutable_data.get("reference_id"):
            mutable_data["reference_id"] = mutable_data.pop("referenceId")

        # Normalize purpose (case-insensitive)
        raw_purpose = mutable_data.get("purpose")
        valid_purposes = {c[0]: c[0] for c in PaymentPurpose.choices}
        if raw_purpose:
            norm = str(raw_purpose).strip().upper()
            mutable_data["purpose"] = valid_purposes.get(norm, PaymentPurpose.SUBSCRIPTION)
        else:
            mutable_data["purpose"] = PaymentPurpose.SUBSCRIPTION

        # Normalize amount
        if "amount" not in mutable_data or mutable_data.get("amount") is None or mutable_data.get("amount") == "":
            mutable_data["amount"] = Decimal("0.00")

        for k in ("gstPercentage", "gst", "gstRate", "gst_rate"):
            if k in mutable_data and "gst_percentage" not in mutable_data:
                mutable_data["gst_percentage"] = mutable_data.pop(k)
        if mutable_data.get("gst_percentage") == "":
            mutable_data["gst_percentage"] = None

        return super().to_internal_value(mutable_data)


class VerifyPaymentSerializer(serializers.Serializer):
    transaction_id = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    transactionId = serializers.CharField(max_length=50, required=False, allow_blank=True, write_only=True)
    razorpay_order_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    razorpayOrderId = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    razorpay_payment_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    razorpayPaymentId = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    razorpay_signature = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    razorpaySignature = serializers.CharField(max_length=255, required=False, allow_blank=True, write_only=True)

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "transactionId" in mutable_data and not mutable_data.get("transaction_id"):
            mutable_data["transaction_id"] = mutable_data.pop("transactionId")
        if "razorpayOrderId" in mutable_data and not mutable_data.get("razorpay_order_id"):
            mutable_data["razorpay_order_id"] = mutable_data.pop("razorpayOrderId")
        if "razorpayPaymentId" in mutable_data and not mutable_data.get("razorpay_payment_id"):
            mutable_data["razorpay_payment_id"] = mutable_data.pop("razorpayPaymentId")
        if "razorpaySignature" in mutable_data and not mutable_data.get("razorpay_signature"):
            mutable_data["razorpay_signature"] = mutable_data.pop("razorpaySignature")
        return super().to_internal_value(mutable_data)


class PaymentTransactionSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", read_only=True)
    user_id = serializers.CharField(source="user.user_id", read_only=True)
    user_role = serializers.CharField(source="user.role", read_only=True)
    purpose_display = serializers.CharField(source="get_purpose_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            "id",
            "transaction_id",
            "user",
            "user_id",
            "user_name",
            "user_role",
            "purpose",
            "purpose_display",
            "plan_type",
            "subscription",
            "reference_id",
            "description",
            "amount",
            "gst_percentage",
            "gst_amount",
            "total_amount",
            "currency",
            "payment_method",
            "status",
            "status_display",
            "gateway_order_id",
            "gateway_payment_id",
            "invoice_number",
            "is_fulfilled",
            "is_refunded",
            "refund_amount",
            "refund_reason",
            "refunded_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["transaction_id", "invoice_number", "is_fulfilled", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Add camelCase aliases for React/Vue/Frontend UI tables and cards
        data["transactionId"] = instance.transaction_id
        data["userId"] = instance.user.user_id if instance.user else ""
        data["userName"] = instance.user.name if instance.user else ""
        data["purposeDisplay"] = instance.get_purpose_display()
        data["statusDisplay"] = instance.get_status_display()
        data["referenceId"] = instance.reference_id or ""
        data["totalAmount"] = float(instance.total_amount)
        data["amountPaise"] = int(instance.total_amount * 100)
        data["invoiceNumber"] = instance.invoice_number or ""
        data["gatewayOrderId"] = instance.gateway_order_id or ""
        data["gatewayPaymentId"] = instance.gateway_payment_id or ""
        data["paymentMethod"] = instance.payment_method
        data["isFulfilled"] = instance.is_fulfilled
        data["isRefunded"] = instance.is_refunded
        data["createdAt"] = instance.created_at
        data["updatedAt"] = instance.updated_at

        from .invoice_utils import PLAN_TYPE_LABELS, resolve_txn_gst_rate, resolve_txn_plan_type
        resolved_pt = resolve_txn_plan_type(instance)
        resolved_gst = resolve_txn_gst_rate(instance)
        data["plan_type"] = resolved_pt
        data["planType"] = resolved_pt
        data["plan_type_label"] = PLAN_TYPE_LABELS.get(resolved_pt, "Subscription Plan")
        data["planTypeLabel"] = data["plan_type_label"]
        data["gst_percentage"] = resolved_gst
        data["gstPercentage"] = resolved_gst
        data["userRole"] = instance.user.role if instance.user else ""
        data["invoice_url"] = f"/api/payments/invoice/{instance.transaction_id}/"
        data["invoiceUrl"] = data["invoice_url"]
        data["download_url"] = f"/api/payments/invoice/{instance.transaction_id}/download/"
        data["downloadUrl"] = data["download_url"]
        return data


class InvoiceDetailSerializer(serializers.Serializer):
    invoice_number = serializers.CharField()
    transaction_id = serializers.CharField()
    date = serializers.DateTimeField()
    customer = serializers.DictField()
    seller = serializers.DictField()
    items = serializers.ListField()
    subtotal = serializers.FloatField()
    gst_rate = serializers.FloatField()
    gst_amount = serializers.FloatField()
    total = serializers.FloatField()
    currency = serializers.CharField()
    payment_status = serializers.CharField()
    payment_method = serializers.CharField()


class AdminRefundSerializer(serializers.Serializer):
    refund_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1.00"))
    reason = serializers.CharField(max_length=500, default="Customer requested refund")
