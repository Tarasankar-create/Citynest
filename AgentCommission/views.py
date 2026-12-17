import csv
import io
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.permissions import IsPlatformAdmin
from .models import (
    AgentBankProfile,
    AgentPayout,
    BrokerageConfig,
    CommissionDeal,
    CommissionRule,
    CommissionType,
    DealCategory,
    DealStatus,
    PayoutStatus,
    RuleScope,
)
from .serializers import (
    AgentBankProfileSerializer,
    AgentPayoutSerializer,
    BrokerageConfigSerializer,
    CommissionAgentDropdownSerializer,
    CommissionCalculatePreviewSerializer,
    CommissionDealSerializer,
    CommissionRuleSerializer,
    CommissionSummaryKPISerializer,
    normalize_deal_category,
    parse_flexible_date,
)

User = get_user_model()


def is_platform_admin(user):
    """Check if the requesting user has platform administrative privileges."""
    if not user or not user.is_authenticated:
        return False
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() == "ADMIN"
    )


def is_agent_user(user):
    """Check if the requesting user is an active real estate agent."""
    if not user or not user.is_authenticated:
        return False
    return str(getattr(user, "role", "")).upper() in (
        "CITY_NEST_AGENT",
        "AGENT_BROKER",
        "BUILDER_AGENT",
        "AGENT",
    )


class BrokerageConfigListCreateView(APIView):
    """GET/POST /api/commission/brokerage-configs/ — ManageCommission screen."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        configs = BrokerageConfig.objects.all()
        return Response(BrokerageConfigSerializer(configs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = BrokerageConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        config = serializer.save()
        return Response(BrokerageConfigSerializer(config).data, status=status.HTTP_201_CREATED)


class BrokerageConfigDetailView(APIView):
    """PATCH/DELETE /api/commission/brokerage-configs/<id>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        config = BrokerageConfig.objects.filter(pk=pk).first()
        if not config:
            return Response({"detail": "Configuration not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = BrokerageConfigSerializer(config, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(BrokerageConfigSerializer(config).data)


class CommissionRuleListCreateView(APIView):
    """
    GET/POST /api/commission/rules/ — Manage agent commission rules.
    Supports filtering by ?scope=global or ?scope=agent, ?category=..., and ?search=...
    Admin: sees all rules. Agents: only global rules + their own agent-specific rules.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        qs = CommissionRule.objects.select_related("agent").all()

        # Role-based scoping: non-admin agents only see global + their own rules
        if not is_platform_admin(user):
            if is_agent_user(user) or getattr(user, "role", None) in ("CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT"):
                qs = qs.filter(Q(scope=RuleScope.GLOBAL) | Q(agent=user))
            else:
                # Buyers, service providers, etc. have no business accessing commission rules
                return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        scope = request.query_params.get("scope")
        if scope:
            qs = qs.filter(scope__iexact=scope)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(rule_id__icontains=search)
                | Q(agent__name__icontains=search)
                | Q(agent__user_id__icontains=search)
                | Q(commission_type__icontains=search)
            )

        return Response(CommissionRuleSerializer(qs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = CommissionRuleSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        rule = serializer.save()
        return Response(CommissionRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class CommissionRuleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, identifier):
        if str(identifier).isdigit():
            rule = CommissionRule.objects.filter(pk=int(identifier)).first()
            if rule:
                return rule
        return CommissionRule.objects.filter(rule_id__iexact=str(identifier)).first()

    def get(self, request, pk):
        rule = self.get_object(pk)
        if not rule:
            return Response({"detail": "Rule not found."}, status=status.HTTP_404_NOT_FOUND)
        user = request.user
        is_admin = is_platform_admin(user)
        # Non-admin agents cannot view another agent's confidential rule
        if not is_admin and rule.scope == RuleScope.AGENT and rule.agent != user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        # Non-agent, non-admin roles cannot view rules at all
        if not is_admin and not is_agent_user(user):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        return Response(CommissionRuleSerializer(rule).data)

    def patch(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        rule = self.get_object(pk)
        if not rule:
            return Response({"detail": "Rule not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = CommissionRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(CommissionRuleSerializer(rule).data)

    def delete(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        rule = self.get_object(pk)
        if not rule:
            return Response({"detail": "Rule not found."}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response({"message": "Commission rule deleted successfully."}, status=status.HTTP_200_OK)


class AdminCommissionAgentsView(APIView):
    """GET /api/commission/agents/ — List active agents for dropdown. Admin only."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        if not is_platform_admin(request.user) and getattr(request.user, "role", None) != "ADMIN":
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        agents = User.objects.filter(role__in=["CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT"]).order_by("name")
        return Response(CommissionAgentDropdownSerializer(agents, many=True).data)


class CommissionSummaryKPIView(APIView):
    """GET /api/commission/summary/ — KPI cards for Global Rules, Agent Rules & Total Commission. Admin only."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        if not is_platform_admin(request.user) and getattr(request.user, "role", None) != "ADMIN":
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        global_count = CommissionRule.objects.filter(scope="global").count()
        agent_count = CommissionRule.objects.filter(scope="agent").count()
        active_count = CommissionRule.objects.filter(is_active=True).count()
        total_comm = CommissionDeal.objects.filter(status__in=["approved", "paid"]).aggregate(
            total=Sum("total_commission")
        )["total"] or Decimal("0.00")

        return Response({
            "global_rules_count": global_count,
            "agent_rules_count": agent_count,
            "active_rules_count": active_count,
            "total_commission": float(total_comm),
        })


class CommissionReportView(APIView):
    """GET /api/commission/reports/ — Commission report grouped by agent with date/agent filters.
    Admin: sees all agents. Agents (CITY_NEST_AGENT/AGENT_BROKER): sees their own report only.
    Other roles: 403 Forbidden.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        is_admin = is_platform_admin(user)
        is_agent = is_agent_user(user)

        if not is_admin and not is_agent:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        from_date = request.query_params.get("from_date") or request.query_params.get("fromDate")
        to_date = request.query_params.get("to_date") or request.query_params.get("toDate")
        agent_id = request.query_params.get("agent_id") or request.query_params.get("agentId")

        deals = CommissionDeal.objects.filter(status__in=["approved", "paid"])
        if from_date:
            deals = deals.filter(deal_date__gte=from_date)
        if to_date:
            deals = deals.filter(deal_date__lte=to_date)

        # Non-admin agents can only view their own report, ignoring any agent_id param
        if not is_admin:
            deals = deals.filter(agent=user)
        elif agent_id:
            deals = deals.filter(Q(agent__user_id=agent_id) | Q(agent__id=agent_id if str(agent_id).isdigit() else -1))

        agent_stats = deals.values("agent__id", "agent__user_id", "agent__name").annotate(
            completed_deals=Count("id"),
            total_amount=Sum("deal_value"),
            total_commission=Sum("total_commission"),
            agent_payout=Sum("agent_payout"),
        ).order_by("-total_commission")

        # Preload completed inspection counts from InspectionSlot for accuracy
        inspection_counts = {}
        try:
            from Inspection.models import InspectionSlot
            for s in agent_stats:
                agent_db_id = s["agent__id"]
                if agent_db_id:
                    inspection_counts[agent_db_id] = InspectionSlot.objects.filter(
                        agent_id=agent_db_id, status="completed"
                    ).count()
        except Exception:
            pass  # InspectionSlot app may not be installed in all environments

        results = []
        for s in agent_stats:
            completed_inspections = inspection_counts.get(s["agent__id"], 0)
            results.append({
                "agent_id": s["agent__user_id"],
                "agent_name": s["agent__name"] or s["agent__user_id"],
                "completed_deals": s["completed_deals"],
                "completed_inspections": completed_inspections,
                "total_amount": float(s["total_amount"] or 0),
                "total_commission": float(s["total_commission"] or 0),
                "agent_payout": float(s["agent_payout"] or 0),
            })

        if not results and is_admin and not (from_date or to_date or agent_id):
            agents = User.objects.filter(role__in=["CITY_NEST_AGENT", "AGENT_BROKER"])[:10]
            for a in agents:
                results.append({
                    "agent_id": a.user_id,
                    "agent_name": a.name or a.user_id,
                    "completed_deals": 0,
                    "completed_inspections": 0,
                    "total_amount": 0.0,
                    "total_commission": 0.0,
                    "agent_payout": 0.0,
                })

        return Response({
            "summary": {
                "total_deals": sum(r["completed_deals"] for r in results),
                "total_inspections": sum(r["completed_inspections"] for r in results),
                "total_amount": sum(r["total_amount"] for r in results),
                "total_commission": sum(r["total_commission"] for r in results),
            },
            "results": results,
        })


def compute_deal_commission(category: str, deal_value: Decimal, agent_id=None):
    """
    Unified calculation engine for commission splits.
    Applies:
    1. Agent-specific rule matching category and min_deal_value <= deal_value
    2. Global rule matching category and min_deal_value <= deal_value
    3. Commission caps (rule.max_cap_amount or config.brokerage_cap)
    4. Proportional agent vs platform splits
    5. enable_brokerage=False results in zero commission
    """
    # Normalize category to canonical form
    category = normalize_deal_category(category)

    today = timezone.localdate()
    rule = None

    # Base rule filter for active dates & min_deal_value
    base_q = Q(is_active=True, min_deal_value__lte=deal_value) & (
        Q(effective_from__lte=today) | Q(effective_from__isnull=True)
    ) & (
        Q(effective_to__gte=today) | Q(effective_to__isnull=True)
    )

    if agent_id:
        agent_q = Q(agent__user_id=agent_id) | Q(agent__id=agent_id if str(agent_id).isdigit() else -1)
        rule = (
            CommissionRule.objects.filter(base_q & agent_q, category=category).order_by("-min_deal_value", "-effective_from", "-id").first()
            or CommissionRule.objects.filter(base_q & agent_q & (Q(category="") | Q(category__isnull=True))).order_by("-min_deal_value", "-effective_from", "-id").first()
        )

    if not rule:
        rule = (
            CommissionRule.objects.filter(base_q, Q(category=category), agent__isnull=True).order_by("-min_deal_value", "-effective_from", "-id").first()
            or CommissionRule.objects.filter(base_q, Q(category="") | Q(category__isnull=True), agent__isnull=True).order_by("-min_deal_value", "-effective_from", "-id").first()
        )

    if rule:
        if rule.commission_type == CommissionType.FIXED and rule.fixed_amount is not None:
            total_commission = rule.fixed_amount
            agent_split_pct = rule.agent_split_percentage
            platform_split_pct = rule.platform_split_percentage
            # Cap if configured
            if rule.max_cap_amount is not None and total_commission > rule.max_cap_amount:
                total_commission = rule.max_cap_amount
            agent_payout = (total_commission * (agent_split_pct / Decimal("100"))).quantize(Decimal("0.01"))
            platform_revenue = (total_commission - agent_payout).quantize(Decimal("0.01"))
            comm_rate = ((total_commission / deal_value) * Decimal("100")).quantize(Decimal("0.01")) if deal_value else Decimal("0.00")
        else:
            comm_rate = rule.commission_rate_percentage
            agent_split_pct = rule.agent_split_percentage
            platform_split_pct = rule.platform_split_percentage
            total_commission = (deal_value * (comm_rate / Decimal("100"))).quantize(Decimal("0.01"))
            # Apply max cap amount if defined
            if rule.max_cap_amount is not None and total_commission > rule.max_cap_amount:
                total_commission = rule.max_cap_amount
            agent_payout = (total_commission * (agent_split_pct / Decimal("100"))).quantize(Decimal("0.01"))
            platform_revenue = (total_commission - agent_payout).quantize(Decimal("0.01"))
    else:
        config = BrokerageConfig.objects.filter(category=category, is_active=True).first()
        # Respect enable_brokerage=False: zero commission when brokerage is disabled
        if config and not config.enable_brokerage:
            return {
                "category": category,
                "deal_value": deal_value,
                "commission_rate_applied": Decimal("0.00"),
                "total_commission": Decimal("0.00"),
                "agent_split_percentage": Decimal("0.00"),
                "agent_payout": Decimal("0.00"),
                "platform_split_percentage": Decimal("0.00"),
                "platform_revenue": Decimal("0.00"),
            }
        comm_rate = config.brokerage_percentage if config else Decimal("2.00")
        agent_split_pct = Decimal("70.00")
        platform_split_pct = Decimal("30.00")
        total_commission = (deal_value * (comm_rate / Decimal("100"))).quantize(Decimal("0.01"))
        # Apply brokerage cap if defined
        if config and config.brokerage_cap is not None and total_commission > config.brokerage_cap:
            total_commission = config.brokerage_cap
        agent_payout = (total_commission * (agent_split_pct / Decimal("100"))).quantize(Decimal("0.01"))
        platform_revenue = (total_commission - agent_payout).quantize(Decimal("0.01"))

    return {
        "category": category,
        "deal_value": deal_value,
        "commission_rate_applied": comm_rate,
        "total_commission": total_commission,
        "agent_split_percentage": agent_split_pct,
        "agent_payout": agent_payout,
        "platform_split_percentage": platform_split_pct,
        "platform_revenue": platform_revenue,
    }


class CalculateCommissionPreviewView(APIView):
    """POST /api/commission/deals/calculate-preview/ — Real-time split preview."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CommissionCalculatePreviewSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        category = serializer.validated_data["category"]
        deal_value = Decimal(str(serializer.validated_data["deal_value"]))
        agent_id = serializer.validated_data.get("agent_id")

        result = compute_deal_commission(category, deal_value, agent_id)
        return Response(result)


class CommissionDealListCreateView(APIView):
    """GET/POST /api/commission/deals/ — Transaction ledger."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if is_platform_admin(user):
            qs = CommissionDeal.objects.select_related("agent").all()
        elif is_agent_user(user):
            qs = CommissionDeal.objects.select_related("agent").filter(agent=user)
        else:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(deal_id__icontains=search) |
                Q(invoice_number__icontains=search) |
                Q(client_name__icontains=search) |
                Q(client_mobile__icontains=search) |
                Q(property_title__icontains=search) |
                Q(listing_id__icontains=search) |
                Q(agent__name__icontains=search) |
                Q(agent__user_id__icontains=search)
            )

        from_date = request.query_params.get("fromDate") or request.query_params.get("from_date")
        if from_date:
            from_d = parse_flexible_date(from_date)
            if from_d:
                qs = qs.filter(deal_date__gte=from_d)

        to_date = request.query_params.get("toDate") or request.query_params.get("to_date")
        if to_date:
            to_d = parse_flexible_date(to_date)
            if to_d:
                qs = qs.filter(deal_date__lte=to_d)

        page = request.query_params.get("page")
        if page:
            try:
                page_num = max(1, int(page))
                page_size = max(1, min(100, int(request.query_params.get("page_size") or request.query_params.get("pageSize") or 20)))
                paginator = Paginator(qs, page_size)
                page_obj = paginator.get_page(page_num)
                return Response({
                    "count": paginator.count,
                    "total_pages": paginator.num_pages,
                    "current_page": page_num,
                    "page_size": page_size,
                    "has_next": page_obj.has_next(),
                    "has_previous": page_obj.has_previous(),
                    "results": CommissionDealSerializer(page_obj.object_list, many=True).data,
                })
            except (ValueError, TypeError):
                pass

        return Response(CommissionDealSerializer(qs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user) and not is_agent_user(request.user):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data.copy()
        is_admin = is_platform_admin(request.user)

        # Always bind non-admin agents to themselves as the agent
        if not is_admin:
            data["agent"] = request.user.id

        deal_val_raw = data.get("deal_value") or data.get("dealValue") or 0
        try:
            deal_val = Decimal(str(deal_val_raw))
        except Exception:
            deal_val = Decimal("0")
        category = normalize_deal_category(data.get("category") or DealCategory.RESIDENTIAL_SALE)
        agent_input = data.get("agent") or data.get("agentId") or getattr(request.user, "user_id", None)

        # Security: non-admin agents cannot set status to approved/paid, and cannot manipulate splits
        if not is_admin:
            # Force status to pending — agents cannot self-approve
            data["status"] = DealStatus.PENDING
            # Always recalculate commission splits from the rule engine to prevent tampering
            if deal_val > Decimal("0"):
                splits = compute_deal_commission(category, deal_val, getattr(request.user, "user_id", None))
                data["commission_rate"] = splits["commission_rate_applied"]
                data["total_commission"] = splits["total_commission"]
                data["agent_payout"] = splits["agent_payout"]
                data["platform_revenue"] = splits["platform_revenue"]
        else:
            # Admin: auto-compute splits only if not explicitly provided
            if not data.get("total_commission") and not data.get("totalCommission") and deal_val > Decimal("0"):
                splits = compute_deal_commission(category, deal_val, agent_input)
                data["commission_rate"] = splits["commission_rate_applied"]
                data["total_commission"] = splits["total_commission"]
                data["agent_payout"] = splits["agent_payout"]
                data["platform_revenue"] = splits["platform_revenue"]
            # Auto-derive commission_rate if total_commission was provided without it
            if (data.get("total_commission") or data.get("totalCommission")) and not (data.get("commission_rate") or data.get("commissionRate")) and deal_val > Decimal("0"):
                total_comm = Decimal(str(data.get("total_commission") or data.get("totalCommission") or 0))
                data["commission_rate"] = ((total_comm / deal_val) * Decimal("100")).quantize(Decimal("0.01"))

        serializer = CommissionDealSerializer(data=data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        deal = serializer.save()
        return Response(CommissionDealSerializer(deal).data, status=status.HTTP_201_CREATED)


class CommissionDealDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, deal_id):
        deal = CommissionDeal.objects.select_related("agent").filter(
            Q(deal_id=deal_id) | Q(id=deal_id if str(deal_id).isdigit() else None)
        ).first()
        if not deal:
            return Response({"detail": "Deal not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_platform_admin(request.user) and deal.agent != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(CommissionDealSerializer(deal).data)

    def patch(self, request, deal_id):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        deal = CommissionDeal.objects.filter(
            Q(deal_id=deal_id) | Q(id=deal_id if str(deal_id).isdigit() else None)
        ).first()
        if not deal:
            return Response({"detail": "Deal not found."}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy()

        # Guard: Cannot cancel a deal that has already been paid out!
        new_status = data.get("status")
        if deal.status == DealStatus.PAID and new_status in (DealStatus.CANCELLED, "cancelled"):
            return Response(
                {"detail": "Paid deals cannot be cancelled directly. Please reverse or adjust the associated payout record first."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Guard: Cannot edit financial amounts on a PAID deal without first reversing its payout
        financial_fields = {"deal_value", "dealValue", "total_commission", "totalCommission",
                            "agent_payout", "agentPayout", "platform_revenue", "platformRevenue",
                            "commission_rate", "commissionRate"}
        if deal.status == DealStatus.PAID and any(f in data for f in financial_fields):
            return Response(
                {"detail": "Financial amounts on a PAID deal cannot be modified. Please reverse the payout first via /payouts/<id>/reverse/."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # If deal_value or commission_rate is updated without total_commission, recalculate splits
        if ("deal_value" in data or "dealValue" in data or "commission_rate" in data or "commissionRate" in data) and not ("total_commission" in data or "totalCommission" in data):
            new_val = Decimal(str(data.get("deal_value") or data.get("dealValue") or deal.deal_value))
            cat = normalize_deal_category(data.get("category") or deal.category)
            splits = compute_deal_commission(cat, new_val, deal.agent.user_id if deal.agent else None)
            data["commission_rate"] = splits["commission_rate_applied"]
            data["total_commission"] = splits["total_commission"]
            data["agent_payout"] = splits["agent_payout"]
            data["platform_revenue"] = splits["platform_revenue"]

        serializer = CommissionDealSerializer(deal, data=data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(CommissionDealSerializer(deal).data)


class AgentPayoutListCreateView(APIView):
    """GET/POST /api/commission/payouts/ — Manage disbursements."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if is_platform_admin(user):
            qs = AgentPayout.objects.select_related("agent").prefetch_related("deals").all()
        elif is_agent_user(user):
            qs = AgentPayout.objects.select_related("agent").prefetch_related("deals").filter(agent=user)
        else:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(payout_id__icontains=search) |
                Q(transaction_reference__icontains=search) |
                Q(beneficiary_name__icontains=search) |
                Q(bank_account_number__icontains=search) |
                Q(upi_id__icontains=search) |
                Q(agent__name__icontains=search) |
                Q(agent__user_id__icontains=search)
            )

        from_date = request.query_params.get("fromDate") or request.query_params.get("from_date")
        if from_date:
            from_d = parse_flexible_date(from_date)
            if from_d:
                qs = qs.filter(paid_at__date__gte=from_d)

        to_date = request.query_params.get("toDate") or request.query_params.get("to_date")
        if to_date:
            to_d = parse_flexible_date(to_date)
            if to_d:
                qs = qs.filter(paid_at__date__lte=to_d)

        page = request.query_params.get("page")
        if page:
            try:
                page_num = max(1, int(page))
                page_size = max(1, min(100, int(request.query_params.get("page_size") or request.query_params.get("pageSize") or 20)))
                paginator = Paginator(qs, page_size)
                page_obj = paginator.get_page(page_num)
                return Response({
                    "count": paginator.count,
                    "total_pages": paginator.num_pages,
                    "current_page": page_num,
                    "page_size": page_size,
                    "has_next": page_obj.has_next(),
                    "has_previous": page_obj.has_previous(),
                    "results": AgentPayoutSerializer(page_obj.object_list, many=True).data,
                })
            except (ValueError, TypeError):
                pass

        return Response(AgentPayoutSerializer(qs, many=True).data)

    def post(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            serializer = AgentPayoutSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            # Concurrency row-locking guard against double payout race conditions
            deal_ids = request.data.get("deals") or []
            if deal_ids:
                locked_deals = list(
                    CommissionDeal.objects.select_for_update().filter(id__in=deal_ids)
                )
                for d in locked_deals:
                    if d.status == DealStatus.PAID:
                        return Response(
                            {"detail": f"Deal '{d.deal_id}' has already been paid out and cannot be included in a new payout."},
                            status=status.HTTP_400_BAD_REQUEST
                        )

            payout = serializer.save()
            # If created with completed status, mark associated deals as PAID
            if payout.status == PayoutStatus.COMPLETED:
                payout.deals.exclude(status=DealStatus.PAID).update(status=DealStatus.PAID)

            return Response(AgentPayoutSerializer(payout).data, status=status.HTTP_201_CREATED)


class AgentPayoutDetailView(APIView):
    """GET/PATCH/DELETE /api/commission/payouts/<pk>/ — Payout lifecycle."""
    permission_classes = [IsAuthenticated]

    def get_object(self, identifier):
        if str(identifier).isdigit():
            obj = AgentPayout.objects.select_related("agent").filter(pk=int(identifier)).first()
            if obj:
                return obj
        return AgentPayout.objects.select_related("agent").filter(payout_id__iexact=str(identifier)).first()

    def get(self, request, pk):
        payout = self.get_object(pk)
        if not payout:
            return Response({"detail": "Payout not found."}, status=status.HTTP_404_NOT_FOUND)
        if not is_platform_admin(request.user) and payout.agent != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        return Response(AgentPayoutSerializer(payout).data)

    def patch(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            payout = self.get_object(pk)
            if not payout:
                return Response({"detail": "Payout not found."}, status=status.HTTP_404_NOT_FOUND)

            # Guard: Completed payouts are immutable — financial amounts and deals cannot be changed directly.
            # Use /payouts/<id>/reverse/ to undo a completed payout.
            immutable_fields = {"amount", "gross_amount", "grossAmount", "tds_percentage", "tdsPercentage",
                                "deals", "agent", "agentId"}
            if payout.status == PayoutStatus.COMPLETED and any(f in request.data for f in immutable_fields):
                return Response(
                    {"detail": "Completed payouts are immutable. Financial amounts and deal associations cannot be changed. Use /payouts/<id>/reverse/ to reverse this payout first."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            old_status = payout.status
            serializer = AgentPayoutSerializer(payout, data=request.data, partial=True)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            payout = serializer.save()

            # If status transitioned to COMPLETED, immediately mark all deals as PAID
            if payout.status == PayoutStatus.COMPLETED and old_status != PayoutStatus.COMPLETED:
                payout.deals.exclude(status=DealStatus.PAID).update(status=DealStatus.PAID)

            # Reversal / Failure handling: If payout is marked failed or reversed, revert deals back to APPROVED
            elif old_status == PayoutStatus.COMPLETED and payout.status in (PayoutStatus.FAILED, PayoutStatus.REVERSED, "cancelled"):
                payout.deals.filter(status=DealStatus.PAID).update(status=DealStatus.APPROVED)

            return Response(AgentPayoutSerializer(payout).data)

    def delete(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            payout = self.get_object(pk)
            if not payout:
                return Response({"detail": "Payout not found."}, status=status.HTTP_404_NOT_FOUND)

            if payout.status == PayoutStatus.COMPLETED:
                return Response(
                    {"detail": "Completed payouts cannot be deleted directly. Please reverse the payout first via the reverse endpoint."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Revert any attached deals to approved before deleting
            payout.deals.filter(status=DealStatus.PAID).update(status=DealStatus.APPROVED)
            payout.delete()
            return Response({"message": "Payout deleted successfully."}, status=status.HTTP_200_OK)


class AgentPayoutReverseView(APIView):
    """POST /api/commission/payouts/<pk>/reverse/ — Reverse a completed/processing payout and reopen deals."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not is_platform_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            if str(pk).isdigit():
                payout = AgentPayout.objects.select_for_update().filter(pk=int(pk)).first()
            else:
                payout = AgentPayout.objects.select_for_update().filter(payout_id__iexact=str(pk)).first()

            if not payout:
                return Response({"detail": "Payout not found."}, status=status.HTTP_404_NOT_FOUND)

            if payout.status == PayoutStatus.REVERSED:
                return Response({"detail": f"Payout '{payout.payout_id}' is already reversed."}, status=status.HTTP_400_BAD_REQUEST)

            reason = request.data.get("reason", "Payout reversed by admin.")
            old_status = payout.status
            payout.status = PayoutStatus.REVERSED
            payout.remarks = f"{payout.remarks or ''} | REVERSED: {reason}".strip(" |")
            payout.save(update_fields=["status", "remarks", "updated_at"])

            # Reopen all attached deals from PAID back to APPROVED
            reopened_count = payout.deals.filter(status=DealStatus.PAID).update(status=DealStatus.APPROVED)

            return Response({
                "message": f"Payout '{payout.payout_id}' reversed successfully. {reopened_count} deals reopened to 'approved'.",
                "payout": AgentPayoutSerializer(payout).data,
            })


class AgentPayoutExportCSVView(APIView):
    """GET /api/commission/payouts/export/ — Export payouts batch CSV for NetBanking / CMS. Admin only."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):

        qs = AgentPayout.objects.select_related("agent").prefetch_related("deals").all()

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(payout_id__icontains=search) |
                Q(transaction_reference__icontains=search) |
                Q(beneficiary_name__icontains=search) |
                Q(bank_account_number__icontains=search) |
                Q(upi_id__icontains=search) |
                Q(agent__name__icontains=search) |
                Q(agent__user_id__icontains=search)
            )

        from_date = request.query_params.get("fromDate") or request.query_params.get("from_date")
        if from_date:
            from_d = parse_flexible_date(from_date)
            if from_d:
                qs = qs.filter(paid_at__date__gte=from_d)

        to_date = request.query_params.get("toDate") or request.query_params.get("to_date")
        if to_date:
            to_d = parse_flexible_date(to_date)
            if to_d:
                qs = qs.filter(paid_at__date__lte=to_d)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Payout ID",
            "Payment Date",
            "Agent ID",
            "Agent Name",
            "Beneficiary Name",
            "Account Number",
            "IFSC Code",
            "UPI ID",
            "Payment Method",
            "Gross Amount (INR)",
            "TDS Withheld (INR)",
            "Net Payout Amount (INR)",
            "Status",
            "Transaction Ref / UTR",
            "Remarks",
        ])

        for p in qs:
            writer.writerow([
                p.payout_id,
                p.paid_at.strftime("%d/%m/%Y") if p.paid_at else "",
                p.agent.user_id if p.agent else "",
                p.agent.name if p.agent else "",
                p.beneficiary_name or (p.agent.name if p.agent else ""),
                p.bank_account_number,
                p.bank_ifsc,
                p.upi_id,
                p.payment_method,
                f"{p.gross_amount or p.amount:.2f}",
                f"{p.tds_amount:.2f}",
                f"{p.net_amount or p.amount:.2f}",
                p.status,
                p.transaction_reference,
                p.remarks,
            ])

        response = HttpResponse(output.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="agent_payouts_batch.csv"'
        return response


class AgentBankProfileView(APIView):
    """GET/POST/PUT/PATCH /api/commission/agent/banking-profile/ — Manage saved agent banking profile.
    Access restricted to ADMIN, CITY_NEST_AGENT, AGENT_BROKER, BUILDER_AGENT, and AGENT roles only."""
    permission_classes = [IsAuthenticated]

    _ALLOWED_ROLES = ("ADMIN", "CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT")

    def _check_role(self, request):
        role = getattr(request.user, "role", None)
        if not is_platform_admin(request.user) and not is_agent_user(request.user) and role not in self._ALLOWED_ROLES:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        return None

    def get(self, request):
        denied = self._check_role(request)
        if denied:
            return denied
        user = request.user
        agent_id = request.query_params.get("agentId") or request.query_params.get("agent_id")
        if agent_id and is_platform_admin(user):
            target_agent = (
                User.objects.filter(user_id=agent_id).first()
                or User.objects.filter(id=agent_id if str(agent_id).isdigit() else -1).first()
            )
            if not target_agent:
                return Response({"detail": "Agent not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            target_agent = user

        profile = getattr(target_agent, "commission_bank_profile", None)
        if not profile:
            return Response({
                "agent_id": target_agent.user_id,
                "agent_name": target_agent.name,
                "has_profile": False,
                "detail": "No banking profile configured yet."
            }, status=status.HTTP_200_OK)

        return Response(AgentBankProfileSerializer(profile).data)

    def post(self, request):
        denied = self._check_role(request)
        if denied:
            return denied
        user = request.user
        agent_id = request.data.get("agentId") or request.data.get("agent_id")
        if agent_id and is_platform_admin(user):
            target_agent = (
                User.objects.filter(user_id=agent_id).first()
                or User.objects.filter(id=agent_id if str(agent_id).isdigit() else -1).first()
            )
            if not target_agent:
                return Response({"detail": "Agent not found."}, status=status.HTTP_404_NOT_FOUND)
        else:
            target_agent = user

        profile, _ = AgentBankProfile.objects.get_or_create(
            agent=target_agent,
            defaults={
                "beneficiary_name": target_agent.name,
                "bank_account_number": "",
                "bank_ifsc": "",
            }
        )
        serializer = AgentBankProfileSerializer(profile, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()

        # Security: Only platform admins can toggle is_verified status
        if is_platform_admin(request.user):
            if "isVerified" in request.data or "is_verified" in request.data:
                verified_val = request.data.get("isVerified") if "isVerified" in request.data else request.data.get("is_verified")
                profile.is_verified = bool(verified_val)
                profile.save(update_fields=["is_verified", "updated_at"])

        return Response(AgentBankProfileSerializer(profile).data, status=status.HTTP_200_OK)

    patch = post
    put = post


class AgentMyEarningsView(APIView):
    """GET /api/commission/agent/my-earnings/ — Logged in agent earnings summary.
    Access restricted to ADMIN, CITY_NEST_AGENT, AGENT_BROKER, BUILDER_AGENT, and AGENT roles only."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        role = getattr(request.user, "role", None)
        if not is_platform_admin(request.user) and not is_agent_user(request.user) and role not in ("ADMIN", "CITY_NEST_AGENT", "AGENT_BROKER", "BUILDER_AGENT", "AGENT"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        agent = request.user
        deals = CommissionDeal.objects.filter(agent=agent)

        total_deals_count = deals.count()
        total_sales_volume = deals.aggregate(s=Sum("deal_value"))["s"] or Decimal("0.00")
        total_earnings = deals.filter(status__in=["approved", "paid"]).aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")
        paid_earnings = deals.filter(status="paid").aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")
        pending_payout = total_earnings - paid_earnings

        recent_deals = deals.order_by("-deal_date")[:10]

        return Response({
            "agent_id": agent.user_id,
            "agent_name": agent.name,
            "summary": {
                "total_deals_closed": total_deals_count,
                "total_sales_volume": total_sales_volume,
                "total_earnings": total_earnings,
                "paid_earnings": paid_earnings,
                "pending_payout": pending_payout,
            },
            "recent_deals": CommissionDealSerializer(recent_deals, many=True).data,
        })


class PlatformRevenueSummaryView(APIView):
    """GET /api/commission/revenue/summary/ — Revenue page & PDF export backend. Admin only."""
    permission_classes = [IsPlatformAdmin]

    def get(self, request):

        deals = CommissionDeal.objects.all()
        total_volume = deals.aggregate(s=Sum("deal_value"))["s"] or Decimal("0.00")
        total_commission_collected = deals.aggregate(s=Sum("total_commission"))["s"] or Decimal("0.00")
        total_platform_revenue = deals.aggregate(s=Sum("platform_revenue"))["s"] or Decimal("0.00")
        total_agent_payouts = deals.aggregate(s=Sum("agent_payout"))["s"] or Decimal("0.00")

        deals_by_category = deals.values("category").annotate(
            count=Count("id"),
            volume=Sum("deal_value"),
            revenue=Sum("platform_revenue"),
        ).order_by("-revenue")

        return Response({
            "kpi_overview": {
                "total_deals_count": deals.count(),
                "total_sales_volume": total_volume,
                "total_commission_collected": total_commission_collected,
                "platform_net_revenue": total_platform_revenue,
                "total_agent_payouts": total_agent_payouts,
            },
            "category_breakdown": list(deals_by_category),
        })


class CommissionDealExportCSVView(APIView):
    """GET /api/commission/deals/export/ — Export deals ledger as CSV download."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if is_platform_admin(user):
            qs = CommissionDeal.objects.select_related("agent").all()
        elif is_agent_user(user):
            qs = CommissionDeal.objects.select_related("agent").filter(agent=user)
        else:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            qs = qs.filter(
                Q(deal_id__icontains=search) |
                Q(invoice_number__icontains=search) |
                Q(client_name__icontains=search) |
                Q(client_mobile__icontains=search) |
                Q(property_title__icontains=search) |
                Q(listing_id__icontains=search) |
                Q(agent__name__icontains=search) |
                Q(agent__user_id__icontains=search)
            )

        from_date = request.query_params.get("fromDate") or request.query_params.get("from_date")
        if from_date:
            from_d = parse_flexible_date(from_date)
            if from_d:
                qs = qs.filter(deal_date__gte=from_d)

        to_date = request.query_params.get("toDate") or request.query_params.get("to_date")
        if to_date:
            to_d = parse_flexible_date(to_date)
            if to_d:
                qs = qs.filter(deal_date__lte=to_d)

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="commission_deals_ledger.csv"'

        writer = csv.writer(response)
        writer.writerow([
            "Deal ID",
            "Date",
            "Agent ID",
            "Agent Name",
            "Category",
            "Property Title",
            "Listing ID",
            "Client Name",
            "Client Mobile",
            "Deal Value (INR)",
            "Commission Rate (%)",
            "Total Commission (INR)",
            "Agent Payout (INR)",
            "Platform Revenue (INR)",
            "Status",
            "Invoice Number",
        ])

        for deal in qs:
            writer.writerow([
                deal.deal_id,
                deal.deal_date.strftime("%d/%m/%Y") if deal.deal_date else "",
                deal.agent.user_id if deal.agent else "",
                deal.agent.name if deal.agent else "",
                deal.category,
                deal.property_title,
                deal.listing_id or "",
                deal.client_name,
                deal.client_mobile,
                f"{deal.deal_value:.2f}",
                f"{deal.commission_rate:.2f}",
                f"{deal.total_commission:.2f}",
                f"{deal.agent_payout:.2f}",
                f"{deal.platform_revenue:.2f}",
                deal.status,
                deal.invoice_number or "",
            ])

        return response


class CommissionDealInvoiceView(APIView):
    """GET /api/commission/deals/<deal_id>/invoice/ — Retrieve formatted invoice for a deal."""
    permission_classes = [IsAuthenticated]

    def get(self, request, deal_id):
        deal = CommissionDeal.objects.select_related("agent").filter(
            Q(deal_id=deal_id) | Q(id=deal_id if str(deal_id).isdigit() else None)
        ).first()
        if not deal:
            return Response({"detail": "Deal not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_platform_admin(request.user) and deal.agent != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Standard Indian Brokerage TDS calculation (5% under Section 194H)
        tds_estimated = (deal.agent_payout * Decimal("0.05")).quantize(Decimal("0.01"))
        net_disbursable = (deal.agent_payout - tds_estimated).quantize(Decimal("0.01"))

        invoice_data = {
            "invoice_number": deal.invoice_number,
            "deal_id": deal.deal_id,
            "issue_date": deal.deal_date.strftime("%d/%m/%Y") if deal.deal_date else "",
            "deal_status": deal.status,
            "agent": {
                "id": deal.agent.id if deal.agent else None,
                "agent_id": deal.agent.user_id if deal.agent else None,
                "name": deal.agent.name if deal.agent else None,
                "email": deal.agent.email if deal.agent else None,
                "phone": getattr(deal.agent, "mobile_number", "") or getattr(deal.agent, "phone_number", ""),
            },
            "client": {
                "name": deal.client_name,
                "mobile": deal.client_mobile,
            },
            "property": {
                "title": deal.property_title,
                "listing_id": deal.listing_id or "",
                "city": deal.city or "",
                "category": deal.category,
            },
            "financials": {
                "deal_value": float(deal.deal_value),
                "commission_rate": float(deal.commission_rate),
                "base_commission": float(deal.total_commission),
                "gst_rate": f"{float(deal.gst_rate)}%",
                "gst_amount": float(deal.gst_amount),
                "total_invoiced_to_client": float(deal.total_receivable),
                "platform_revenue": float(deal.platform_revenue),
                "agent_gross_payout": float(deal.agent_payout),
                "estimated_tds_rate": "5%",
                "estimated_tds_amount": float(tds_estimated),
                "estimated_net_payout": float(net_disbursable),
            },
            "company": {
                "name": "CityNest RealTech Private Limited",
                "tagline": "Real Estate & Housing Solution",
                "gstin": "21AABCC1234F1Z5",
                "support_email": "support@citynest.in",
            }
        }
        return Response(invoice_data)
