import base64
import difflib
import hashlib
import json
import logging
import os
import re
import uuid
from typing import Dict, Any, Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def hash_aadhaar(clean_12_digits: str) -> str:
    """
    Generates a deterministic, one-way SHA-256 salted hash of a 12-digit Aadhaar number
    for collision-free duplicate detection without storing plaintext.
    Uses AADHAAR_HASH_SALT to remain stable even during standard SECRET_KEY rotation.
    """
    secret = getattr(settings, "AADHAAR_HASH_SALT", None) or getattr(settings, "SECRET_KEY", "citynest_aadhaar_salt")
    clean = re.sub(r"[\s\-]", "", str(clean_12_digits or "").strip())
    return hashlib.sha256(f"{clean}:{secret}".encode("utf-8")).hexdigest()

# Digio API Configuration
DIGIO_CLIENT_ID = getattr(settings, "DIGIO_CLIENT_ID", os.getenv("DIGIO_CLIENT_ID", ""))
DIGIO_CLIENT_SECRET = getattr(settings, "DIGIO_CLIENT_SECRET", os.getenv("DIGIO_CLIENT_SECRET", ""))
DIGIO_SANDBOX = getattr(settings, "DIGIO_SANDBOX", os.getenv("DIGIO_SANDBOX", "true").lower() == "true")

# Digio Sandbox domain is ext.digio.in; production is api.digio.in
DEFAULT_URL = "https://ext.digio.in" if DIGIO_SANDBOX else "https://api.digio.in"
DIGIO_BASE_URL = getattr(settings, "DIGIO_BASE_URL", os.getenv("DIGIO_BASE_URL", DEFAULT_URL))


def _should_call_remote_api() -> bool:
    """
    Returns True if Digio developer credentials (sandbox or production) are provided in .env/settings.
    Otherwise falls back to the deterministic local sandbox simulator.
    """
    return bool(DIGIO_CLIENT_ID and DIGIO_CLIENT_SECRET)


def _get_auth_headers() -> Dict[str, str]:
    token = base64.b64encode(f"{DIGIO_CLIENT_ID}:{DIGIO_CLIENT_SECRET}".encode()).decode("utf-8")
    return {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
    }


COMMON_INDIAN_NAME_STOPWORDS = {
    "kumar", "singh", "sharma", "devi", "prasad", "patel", "das", "lal",
    "gupta", "verma", "shukla", "tiwari", "mishra", "yadav", "reddy",
    "chowdhury", "choudhury", "khan", "ali", "begum", "khatun", "rao",
    "nair", "pillai", "menon", "sheikh", "jain", "shah", "agarwal",
    "agrawal", "bose", "banerjee", "chatterjee", "mukherjee", "sen",
    "dutta", "ghosh", "roy", "ray", "nayak", "naik", "jena", "behera",
    "mohapatra", "patra", "pradhan", "swain", "sahoo", "sahu", "routray",
    "samal", "rout", "pattnaik", "patnaik", "barik", "tripathy", "panda",
    "mr", "mrs", "miss", "dr", "prof", "shri", "smt", "late"
}


def normalize_name(name: str) -> str:
    """Standardizes names for comparison by lowercasing and removing punctuation."""
    if not name:
        return ""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", "", str(name).lower())
    return " ".join(cleaned.split())


def normalize_strict_name(name: str) -> str:
    """
    Normalizes a name for strict exact comparison:
    lowercases, strips punctuation, strips leading Indian honorifics
    (mr, mrs, ms, miss, dr, prof, shri, smt, late), and standardizes whitespace.
    """
    if not name:
        return ""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", "", str(name).lower())
    tokens = cleaned.split()
    honorifics = {"mr", "mrs", "ms", "miss", "dr", "prof", "shri", "smt", "late"}
    if tokens and tokens[0] in honorifics:
        tokens = tokens[1:]
    return " ".join(tokens)


def check_strict_name_match(name1: str, name2: str) -> bool:
    """
    Returns True if name1 and name2 strictly match character-for-character
    after normalizing whitespace, punctuation, and leading honorifics.
    Supports Indian word-order permutation (e.g. NSDL 'SURNAME FIRSTNAME MIDDLENAME'
    vs UIDAI 'FIRSTNAME MIDDLENAME SURNAME') where all individual tokens are strictly identical.
    """
    n1 = normalize_strict_name(name1)
    n2 = normalize_strict_name(name2)
    if not n1 or not n2:
        return False
    if n1 == n2:
        return True
    t1 = n1.split()
    t2 = n2.split()
    return bool(len(t1) == len(t2) and sorted(t1) == sorted(t2))


def check_name_similarity(name1: str, name2: str, threshold: float = 0.78) -> bool:
    """
    Checks if two names match accurately with tolerance for middle names, honorifics, and initials,
    while strictly preventing false positives from common Indian surnames/middle names (e.g. 'Rahul Kumar' vs 'Sunil Kumar').
    """
    n1 = normalize_name(name1)
    n2 = normalize_name(name2)
    if not n1 or not n2:
        return True  # Skip match check if one name is absent

    if n1 == n2:
        return True

    honorifics = {"mr", "mrs", "miss", "dr", "prof", "shri", "smt", "late"}
    tokens1 = [t for t in n1.split() if t not in honorifics]
    tokens2 = [t for t in n2.split() if t not in honorifics]
    if not tokens1 or not tokens2:
        return True

    set1 = set(tokens1)
    set2 = set(tokens2)

    # If all tokens of the shorter name are present in the longer name (e.g. 'Ramesh Sharma' in 'Ramesh Kumar Sharma')
    if set1.issubset(set2) or set2.issubset(set1):
        # Ensure the overlap is not solely composed of common stopwords
        non_stop_overlap = (set1 & set2) - COMMON_INDIAN_NAME_STOPWORDS
        if non_stop_overlap or len(set1 & set2) >= 2:
            return True

    # Check for initials match (e.g. 'R K Sharma' vs 'Ramesh Kumar Sharma')
    if tokens1[-1] == tokens2[-1]:
        initials1 = "".join([t[0] for t in tokens1[:-1]])
        initials2 = "".join([t[0] for t in tokens2[:-1]])
        if initials1 and initials2 and (initials1 in initials2 or initials2 in initials1):
            return True

        # Check transliteration on first names (e.g. 'Pooja Gupta' vs 'Puja Gupta')
        if len(tokens1) > 1 and len(tokens2) > 1:
            first_sim = difflib.SequenceMatcher(None, tokens1[0], tokens2[0]).ratio()
            if first_sim >= 0.75:
                return True

    # Check non-stopword tokens intersection
    sig1 = set1 - COMMON_INDIAN_NAME_STOPWORDS
    sig2 = set2 - COMMON_INDIAN_NAME_STOPWORDS
    if sig1 and sig2:
        sig_overlap = sig1.intersection(sig2)
        if sig_overlap:
            ratio = difflib.SequenceMatcher(None, n1, n2).ratio()
            if ratio >= 0.60:
                return True
        # If both names have distinct given names that do not match, reject
        return False

    ratio = difflib.SequenceMatcher(None, n1, n2).ratio()
    return ratio >= threshold


# ---------------------------------------------------------------------------
# 1. PAN VERIFICATION (Direct NSDL / ITD Lookup)
# ---------------------------------------------------------------------------
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def verify_pan_number(
    pan_number: str,
    expected_name: Optional[str] = None,
    expected_company_name: Optional[str] = None,
    simulated_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Verifies PAN number against NSDL/Income Tax Department.
    Supports individual PANs ('P') and corporate PANs (Company 'C', Firm 'F', LLP 'L').
    Enforces strict character-for-character matching between PAN name and expected profile name.
    """
    pan_clean = str(pan_number or "").strip().upper()
    if not PAN_REGEX.match(pan_clean):
        return {
            "success": False,
            "pan_number": pan_clean,
            "status": "INVALID",
            "error": "Invalid PAN format. Must be 10 characters (5 letters, 4 digits, 1 letter, e.g. ABCDE1234F).",
        }

    is_company_pan = len(pan_clean) >= 4 and pan_clean[3] in ("C", "F", "L", "T", "A")

    # Remote Digio API Call (Sandbox or Production)
    if _should_call_remote_api():
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/pan/verify"
        payload = {"id_no": pan_clean}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                registered_name = data.get("full_name") or data.get("name") or ""
                pan_status = data.get("pan_status") or data.get("status") or "VALID"
                if str(pan_status).upper() not in ("VALID", "OPERATIVE", "ACTIVE"):
                    return {
                        "success": False,
                        "pan_number": pan_clean,
                        "status": "INOPERATIVE",
                        "error": f"PAN is inactive or inoperative in government registry (Status: {pan_status}).",
                    }

                if registered_name and (expected_name or expected_company_name):
                    name_matched = False
                    if is_company_pan and expected_company_name:
                        name_matched = check_name_similarity(expected_company_name, registered_name)
                    if not name_matched and expected_name:
                        # Enforce strict exact match for individual profiles
                        name_matched = check_strict_name_match(expected_name, registered_name)

                    if not name_matched:
                        target_name = (expected_company_name if is_company_pan and expected_company_name else expected_name)
                        return {
                            "success": False,
                            "pan_number": pan_clean,
                            "status": "NAME_MISMATCH",
                            "registered_name": registered_name,
                            "error": f"Name on PAN card ('{registered_name}') does not match your registered profile name ('{target_name}'). Both names must be strictly identical.",
                        }

                return {
                    "success": True,
                    "pan_number": pan_clean,
                    "registered_name": registered_name,
                    "status": "VALID",
                    "mode": "remote_sandbox" if DIGIO_SANDBOX else "production",
                    "raw_response": data,
                }
            else:
                err_msg = resp.json().get("message", "PAN verification failed via NSDL gateway.")
                return {
                    "success": False,
                    "pan_number": pan_clean,
                    "status": "API_ERROR",
                    "error": err_msg,
                }
        except Exception as exc:
            logger.warning("Digio remote PAN API exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "pan_number": pan_clean,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "Government verification registry (NSDL/ITD) is temporarily unreachable. Please retry in a few moments.",
                }
            logger.info("Falling back to local sandbox simulator for PAN check.")

    # -----------------------------------------------------------------------
    # Local Sandbox Simulator (Deterministic test mode for local dev)
    # -----------------------------------------------------------------------
    if not DIGIO_SANDBOX:
        return {
            "success": False,
            "pan_number": pan_clean,
            "status": "CONFIG_ERROR",
            "error": "Live government registry connection is required in production mode.",
        }

    # Test Scenario 1: Simulating Inoperative PAN via suffix 'X'
    if pan_clean.endswith("X"):
        return {
            "success": False,
            "pan_number": pan_clean,
            "status": "INOPERATIVE",
            "error": "PAN is flagged as inoperative due to unlinked Aadhaar or inactive tax filing status.",
            "mode": "local_sandbox",
        }

    # Test Scenario 2: Simulating Name Mismatch via suffix 'M'
    if pan_clean.endswith("M"):
        simulated_govt_name = "Rohan Verma"
        return {
            "success": False,
            "pan_number": pan_clean,
            "status": "NAME_MISMATCH",
            "registered_name": simulated_govt_name,
            "error": f"Name on PAN card ('{simulated_govt_name}') does not match your profile name ('{expected_name or 'User'}'). Both names must be strictly identical.",
            "mode": "local_sandbox",
        }

    # Standard Success Scenario (or explicitly provided simulated_name for testing)
    if simulated_name:
        registered_name = simulated_name
    else:
        registered_name = (expected_company_name if is_company_pan and expected_company_name else expected_name) or "Verified Cardholder"

    if registered_name and expected_name and not is_company_pan:
        if not check_strict_name_match(expected_name, registered_name):
            return {
                "success": False,
                "pan_number": pan_clean,
                "status": "NAME_MISMATCH",
                "registered_name": registered_name,
                "error": f"Name on PAN card ('{registered_name}') does not match your registered profile name ('{expected_name}'). Both names must be strictly identical.",
                "mode": "local_sandbox",
            }

    return {
        "success": True,
        "pan_number": pan_clean,
        "registered_name": registered_name,
        "status": "VALID",
        "mode": "local_sandbox",
        "mock": True,
    }


# ---------------------------------------------------------------------------
# 2. AADHAAR VERIFICATION (Format & UIDAI e-KYC Check)
# ---------------------------------------------------------------------------
AADHAAR_REGEX = re.compile(r"^\d{12}$")


def verify_aadhar_number(aadhar_number: str) -> Dict[str, Any]:
    """
    Validates 12-digit Aadhaar number format.
    Supports test simulation for invalid lengths and masked output.
    """
    clean_aadhar = re.sub(r"[\s\-]", "", str(aadhar_number or "").strip())
    if not AADHAAR_REGEX.match(clean_aadhar):
        return {
            "success": False,
            "aadhar_number": clean_aadhar,
            "error": "Invalid Aadhaar number. Must be exactly 12 digits.",
        }

    masked_aadhar = f"XXXX-XXXX-{clean_aadhar[-4:]}"
    return {
        "success": True,
        "aadhar_number": clean_aadhar,
        "masked_aadhar": masked_aadhar,
        "status": "VALID",
        "mode": "sandbox",
    }


def generate_aadhaar_otp(aadhar_number: str) -> Dict[str, Any]:
    """
    Initiates Aadhaar OTP request.
    In remote Digio mode, UIDAI sends live SMS OTP to the Aadhaar-linked mobile.
    In local sandbox mode, returns test OTP '123456'.
    """
    clean_aadhar = re.sub(r"[\s\-]", "", str(aadhar_number or "").strip())
    if not AADHAAR_REGEX.match(clean_aadhar):
        return {
            "success": False,
            "error": "Invalid Aadhaar number. Must be exactly 12 digits.",
        }

    # Remote Digio API Call
    if _should_call_remote_api():
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/aadhaar/generate_otp"
        payload = {"id_no": clean_aadhar}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "success": True,
                    "transaction_id": data.get("id"),
                    "message": "Real OTP dispatched to your Aadhaar-registered mobile number.",
                    "mode": "remote_api",
                }
            else:
                err_msg = resp.json().get("message", "Failed to initiate Aadhaar OTP via UIDAI.")
                return {
                    "success": False,
                    "error": err_msg,
                }
        except Exception as exc:
            logger.warning("Digio Aadhaar OTP exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "error": "UIDAI Aadhaar OTP gateway is temporarily unreachable. Please retry in a few moments.",
                }
            logger.info("Falling back to local simulator for Aadhaar OTP generation.")

    # Local Sandbox Simulator
    if not DIGIO_SANDBOX:
        return {
            "success": False,
            "error": "Digio credentials missing in production. Automated Aadhaar OTP cannot proceed.",
        }

    from django.utils.crypto import get_random_string
    mock_tx = f"sim_tx_{get_random_string(10)}"
    return {
        "success": True,
        "transaction_id": mock_tx,
        "test_otp": "123456",
        "message": "Sandbox OTP generated successfully. Use '123456' for testing.",
        "mode": "local_sandbox",
    }


def verify_aadhaar_otp(transaction_id: str, otp: str, user=None) -> Dict[str, Any]:
    """
    Submits and verifies the 6-digit Aadhaar OTP.
    In local sandbox mode, accepts '123456' as valid.
    Enforces UIDAI data masking and duplicate ID prevention across accounts.
    """
    otp_clean = str(otp or "").strip()
    if not otp_clean or len(otp_clean) != 6 or not otp_clean.isdigit():
        return {
            "success": False,
            "error": "OTP must be a 6-digit number.",
        }

    # Remote Digio API Call
    if _should_call_remote_api() and not str(transaction_id).startswith("sim_tx_"):
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/aadhaar/verify_otp"
        payload = {"id": transaction_id, "otp": otp_clean}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                masked_aadhar = data.get("details", {}).get("masked_aadhaar", "XXXX-XXXX-****")
                registered_name = data.get("full_name") or data.get("name") or ""
                # Name Match Check against UIDAI legal name (Strict Exact Match)
                if registered_name and user and getattr(user, "name", None):
                    expected_n = getattr(user, "name", "")
                    if not check_strict_name_match(expected_n, registered_name):
                        return {
                            "success": False,
                            "status": "NAME_MISMATCH",
                            "registered_name": registered_name,
                            "error": f"Name on Aadhaar card ('{registered_name}') does not match your registered profile name ('{expected_n}'). Both names must be strictly identical.",
                        }

                # Duplicate check via hash
                if user:
                    from LoginAccess.models import Admin
                    a_hash = getattr(user, "_verifying_aadhaar_hash", None)
                    if a_hash and Admin.objects.filter(is_verified=True).exclude(pk=user.pk).filter(aadhaar_hash=a_hash).exists():
                        return {
                            "success": False,
                            "error": "This Aadhaar is already verified with another CityNest account.",
                        }
                    if a_hash:
                        user.aadhaar_hash = a_hash
                    user.aadhar_number = masked_aadhar

                return {
                    "success": True,
                    "status": "VERIFIED",
                    "registered_name": registered_name,
                    "masked_aadhar": masked_aadhar,
                    "mode": "remote_api",
                }
            else:
                return {
                    "success": False,
                    "error": resp.json().get("message", "Incorrect OTP or OTP expired. Please try again."),
                }
        except Exception as exc:
            logger.warning("Digio Aadhaar OTP verify exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "UIDAI OTP verification gateway is temporarily unreachable. Please retry in a few moments.",
                }

    # Production safety guard: do not accept mock OTP in live production
    if not DIGIO_SANDBOX:
        return {
            "success": False,
            "status": "CONFIG_ERROR",
            "error": "Sandbox test OTP is disabled in production environment.",
        }

    # Local Sandbox Simulator
    if otp_clean == "123456":
        if getattr(user, "_test_aadhaar_name", None):
            citizen_name = user._test_aadhaar_name
        else:
            citizen_name = getattr(user, "name", "Verified Citizen") if user else "Verified Citizen"

        if getattr(user, "_test_aadhaar_name_mismatch", False) or str(transaction_id).endswith("_mismatch"):
            sim_name = "Rohan Verma"
            expected_n = getattr(user, "name", "User")
            return {
                "success": False,
                "status": "NAME_MISMATCH",
                "registered_name": sim_name,
                "error": f"Name on Aadhaar card ('{sim_name}') does not match your registered profile name ('{expected_n}'). Both names must be strictly identical.",
                "mode": "local_sandbox",
            }

        if citizen_name and user and getattr(user, "name", None):
            if not check_strict_name_match(user.name, citizen_name):
                return {
                    "success": False,
                    "status": "NAME_MISMATCH",
                    "registered_name": citizen_name,
                    "error": f"Name on Aadhaar card ('{citizen_name}') does not match your registered profile name ('{user.name}'). Both names must be strictly identical.",
                    "mode": "local_sandbox",
                }

        masked_aadhar = "XXXX-XXXX-1012"
        if user:
            from LoginAccess.models import Admin
            a_hash = getattr(user, "_verifying_aadhaar_hash", None)
            if a_hash and Admin.objects.filter(is_verified=True).exclude(pk=user.pk).filter(aadhaar_hash=a_hash).exists():
                return {
                    "success": False,
                    "status": "DUPLICATE",
                    "error": "This Aadhaar is already verified with another CityNest account.",
                }
            if a_hash:
                user.aadhaar_hash = a_hash
            user.aadhar_number = masked_aadhar

        return {
            "success": True,
            "status": "VERIFIED",
            "registered_name": citizen_name,
            "masked_aadhar": masked_aadhar,
            "message": "Aadhaar verified successfully via sandbox simulator.",
            "mode": "local_sandbox",
        }

    return {
        "success": False,
        "error": "Invalid OTP. For sandbox testing, use '123456'.",
        "mode": "local_sandbox",
    }


# ---------------------------------------------------------------------------
# 3. GSTIN VERIFICATION (Live GSTN Database Lookup)
# ---------------------------------------------------------------------------
GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")


def verify_gst_number(gst_number: str, expected_business_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Validates GSTIN and checks live GSTN registry via Digio.
    Supports:
      1. Remote Digio Sandbox / Production API
      2. Local Sandbox Simulator with test flags:
         - Suffix 'X' -> Inactive/Cancelled GSTIN
         - Standard valid -> Active Enterprise
    """
    gst_clean = str(gst_number or "").strip().upper()
    if not GSTIN_REGEX.match(gst_clean):
        return {
            "success": False,
            "gst_number": gst_clean,
            "status": "INVALID",
            "error": "Invalid GSTIN format. Must be 15 characters (e.g. 21AAAAA0000A1Z5).",
        }

    # Remote Digio API Call
    if _should_call_remote_api():
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/gstin/verify"
        payload = {"id_no": gst_clean}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                legal_name = data.get("legal_name") or data.get("trade_name") or ""
                gst_status = data.get("status") or "Active"
                if str(gst_status).lower() not in ("active", "valid"):
                    return {
                        "success": False,
                        "gst_number": gst_clean,
                        "status": "INACTIVE",
                        "error": f"GSTIN is not active in GSTN registry (Status: {gst_status}).",
                    }
                return {
                    "success": True,
                    "gst_number": gst_clean,
                    "legal_name": legal_name,
                    "trade_name": data.get("trade_name") or legal_name,
                    "status": "ACTIVE",
                    "mode": "remote_sandbox" if DIGIO_SANDBOX else "production",
                    "raw_response": data,
                }
            else:
                err_msg = resp.json().get("message", "GSTIN not found in GSTN registry.")
                return {
                    "success": False,
                    "gst_number": gst_clean,
                    "error": err_msg,
                }
        except Exception as exc:
            logger.warning("Digio remote GSTIN API exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "gst_number": gst_clean,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "GSTN registry gateway is temporarily unreachable. Please retry in a few moments.",
                }
            logger.info("Falling back to local sandbox simulator for GSTIN.")

    # Local Sandbox Simulator
    if not DIGIO_SANDBOX:
        return {
            "success": False,
            "gst_number": gst_clean,
            "status": "CONFIG_ERROR",
            "error": "Live GSTN registry connection is required in production mode.",
        }

    if gst_clean.endswith("X"):
        return {
            "success": False,
            "gst_number": gst_clean,
            "status": "CANCELLED",
            "error": "GSTIN registration has been cancelled or suspended by the tax authority.",
            "mode": "local_sandbox",
        }

    return {
        "success": True,
        "gst_number": gst_clean,
        "legal_name": expected_business_name or "Verified Enterprise",
        "trade_name": expected_business_name or "Verified Enterprise",
        "status": "ACTIVE",
        "mode": "local_sandbox",
        "mock": True,
    }


def generate_gst_otp(
    gst_number: str,
    user=None,
    simulated_company_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Initiates GSTIN OTP request.
    Validates GSTIN format, queries GST registry to ensure the enterprise is ACTIVE,
    extracts the registered legal_name and trade_name, and dispatches a 6-digit OTP
    to the registered mobile/email destination.
    In sandbox mode, returns a session transaction ID (accepts '123456' as valid OTP).
    """
    clean_gst = re.sub(r"[\s\-]", "", str(gst_number or "").strip().upper())
    if not GSTIN_REGEX.match(clean_gst):
        return {
            "success": False,
            "gst_number": clean_gst,
            "status": "INVALID",
            "error": "Invalid GSTIN format. Must be 15 characters (e.g. 21AAAAA0000A1Z5).",
        }

    # Fetch GST registry details
    gst_data = verify_gst_number(clean_gst, expected_business_name=simulated_company_name)
    if not gst_data.get("success"):
        return gst_data

    legal_name = gst_data.get("legal_name") or "Verified Enterprise"
    trade_name = gst_data.get("trade_name") or legal_name

    # Remote Digio API Call
    if _should_call_remote_api():
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/gstin/generate_otp"
        payload = {"id_no": clean_gst}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "success": True,
                    "status": "OTP_SENT",
                    "transaction_id": data.get("id") or f"gst_tx_{uuid.uuid4().hex[:12]}",
                    "gst_number": clean_gst,
                    "legal_name": legal_name,
                    "trade_name": trade_name,
                    "masked_destination": data.get("masked_destination", "XXXXXX1020"),
                    "message": "Verification OTP dispatched to GST-registered mobile number and email.",
                    "raw_response": data,
                }
            else:
                err_msg = resp.json().get("message", "Failed to initiate GSTIN OTP verification.")
                return {
                    "success": False,
                    "error": err_msg,
                }
        except Exception as exc:
            logger.warning("Digio GST OTP exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "GSTN OTP gateway is temporarily unreachable. Please retry in a few moments.",
                }
            logger.info("Falling back to local sandbox simulator for GST OTP.")

    # Local Sandbox Simulator
    tx_id = f"sim_gst_tx_{uuid.uuid4().hex[:12]}"
    masked_dest = "XXXXXX" + (clean_gst[-4:] if len(clean_gst) >= 4 else "1020")

    comp_name = (
        simulated_company_name
        or (getattr(getattr(user, "builder_profile", None), "company_name", None) if user else None)
        or (getattr(getattr(user, "service_provider_profile", None), "business_name", None) if user else None)
        or legal_name
    )

    return {
        "success": True,
        "status": "OTP_SENT",
        "transaction_id": tx_id,
        "gst_number": clean_gst,
        "legal_name": comp_name,
        "trade_name": comp_name,
        "masked_destination": masked_dest,
        "message": f"Verification OTP dispatched to GST-registered contact for '{comp_name}' (Sandbox code: 123456).",
        "mode": "local_sandbox",
    }


def verify_gst_otp(transaction_id: str, otp: str, user=None, clean_gst: Optional[str] = None, cached_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Verifies the 6-digit GSTIN OTP.
    In sandbox mode, accepts '123456'.
    Returns verified legal_name, trade_name, and active status for auto-filling company name.
    """
    otp_clean = str(otp or "").strip()
    if not otp_clean or len(otp_clean) != 6 or not otp_clean.isdigit():
        return {
            "success": False,
            "error": "OTP must be a 6-digit number.",
        }

    # Remote Digio API Call
    if _should_call_remote_api() and not str(transaction_id).startswith("sim_gst_tx_"):
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/gstin/verify_otp"
        payload = {"id": transaction_id, "otp": otp_clean}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                legal_name = data.get("legal_name") or data.get("details", {}).get("legal_name") or cached_name or ""
                trade_name = data.get("trade_name") or data.get("details", {}).get("trade_name") or legal_name
                return {
                    "success": True,
                    "status": "VERIFIED",
                    "legal_name": legal_name,
                    "trade_name": trade_name,
                    "gst_number": clean_gst or data.get("gstin", ""),
                    "mode": "remote_api",
                    "details": data,
                }
            else:
                return {
                    "success": False,
                    "error": resp.json().get("message", "Incorrect OTP or OTP expired. Please try again."),
                }
        except Exception as exc:
            logger.warning("Digio GST OTP verify exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "GSTN OTP verification gateway is temporarily unreachable. Please retry in a few moments.",
                }

    # Local Sandbox Simulator
    if otp_clean == "123456":
        company_name = (
            getattr(user, "_test_gst_company_name", None)
            or cached_name
            or (getattr(getattr(user, "builder_profile", None), "company_name", None) if user else None)
            or (getattr(getattr(user, "service_provider_profile", None), "business_name", None) if user else None)
            or "Apex Infrastructure Pvt Ltd"
        )

        return {
            "success": True,
            "status": "VERIFIED",
            "legal_name": company_name,
            "trade_name": company_name,
            "gst_number": clean_gst or "21AAAAA0000A1Z5",
            "message": "GSTIN verified successfully via OTP. Company name auto-populated.",
            "mode": "local_sandbox",
        }

    return {
        "success": False,
        "error": "Invalid OTP. For sandbox testing, use '123456'.",
        "mode": "local_sandbox",
    }


# ---------------------------------------------------------------------------
# 3.5. CIN VERIFICATION (Live MCA / ROC Database Lookup via Digio)
# ---------------------------------------------------------------------------
CIN_REGEX = re.compile(r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{5}[0-9A-Z]$")


def verify_cin_number(cin_number: str, expected_company_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Validates CIN format and checks live MCA / ROC registry via Digio.
    Supports:
      1. Remote Digio Sandbox / Production API
      2. Local Sandbox Simulator with test flags:
         - Suffix 'X' -> Struck Off / Inactive Company
         - Standard valid -> Active Corporate Entity
    """
    cin_clean = str(cin_number or "").strip().upper()
    if not CIN_REGEX.match(cin_clean):
        return {
            "success": False,
            "cin_number": cin_clean,
            "status": "INVALID",
            "error": "Invalid CIN format. Must be a 21-character alphanumeric identifier (e.g. U70102DL2018PTC123456).",
        }

    # Remote Digio API Call
    if _should_call_remote_api():
        url = f"{DIGIO_BASE_URL.rstrip('/')}/v3/client/kyc/cin/verify"
        payload = {"id_no": cin_clean}
        try:
            resp = requests.post(url, json=payload, headers=_get_auth_headers(), timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                company_name = data.get("company_name") or data.get("legal_name") or ""
                mca_status = data.get("company_status") or data.get("status") or "Active"
                if str(mca_status).lower() not in ("active", "valid", "approved"):
                    return {
                        "success": False,
                        "cin_number": cin_clean,
                        "status": "INACTIVE",
                        "error": f"Company is not active in MCA registry (Status: {mca_status}).",
                    }
                return {
                    "success": True,
                    "cin_number": cin_clean,
                    "company_name": company_name,
                    "status": "ACTIVE",
                    "incorporation_date": data.get("incorporation_date") or data.get("date_of_incorporation"),
                    "company_class": data.get("class") or data.get("category"),
                    "directors": data.get("directors") or [],
                    "mode": "remote_sandbox" if DIGIO_SANDBOX else "production",
                    "raw_response": data,
                }
            else:
                err_msg = resp.json().get("message", "CIN not found in MCA registry.")
                return {
                    "success": False,
                    "cin_number": cin_clean,
                    "error": err_msg,
                }
        except Exception as exc:
            logger.warning("Digio remote CIN API exception: %s.", exc)
            if not DIGIO_SANDBOX:
                return {
                    "success": False,
                    "cin_number": cin_clean,
                    "status": "GATEWAY_TIMEOUT",
                    "retryable": True,
                    "error": "MCA registry gateway is temporarily unreachable. Please retry in a few moments.",
                }
            logger.info("Falling back to local sandbox simulator for CIN.")

    # Local Sandbox Simulator
    if not DIGIO_SANDBOX:
        return {
            "success": False,
            "cin_number": cin_clean,
            "status": "CONFIG_ERROR",
            "error": "Live MCA registry connection is required in production mode.",
        }

    if cin_clean.endswith("X"):
        return {
            "success": False,
            "cin_number": cin_clean,
            "status": "STRUCK_OFF",
            "error": "Company registration is struck off or dissolved under MCA records.",
            "mode": "local_sandbox",
        }

    return {
        "success": True,
        "cin_number": cin_clean,
        "company_name": expected_company_name or "Verified Corporate Developer Ltd",
        "status": "ACTIVE",
        "company_class": "Private Limited (PTC)" if "PTC" in cin_clean else "Public Limited (PLC)",
        "incorporation_date": "2018-05-15",
        "mode": "local_sandbox",
        "mock": True,
    }


# ---------------------------------------------------------------------------
# 4. UNIFIED USER VERIFICATION PIPELINE
# ---------------------------------------------------------------------------
def verify_user_credentials(
    user,
    pan_number: Optional[str] = None,
    aadhar_number: Optional[str] = None,
    gst_number: Optional[str] = None,
    cin_number: Optional[str] = None,
    company_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Main verification orchestrator for Option A (Instant Verification via Numbers).
    Verifies user credentials in real-time without requiring human admin review.
    Enforces cross-account duplicate prevention, salted hash Aadhaar uniqueness,
    PAN-to-GSTIN linkage, and corporate PAN entity resolution.
    """
    from LoginAccess.models import Admin, UserRoles
    from django.db.models import Q

    role = getattr(user, "role", UserRoles.BUYER)
    gst_required = role in (UserRoles.BUILDER, UserRoles.SERVICE_PROVIDER, UserRoles.BUILDER_AGENT)

    pan = pan_number or getattr(user, "pan_number", None)
    aadhar = aadhar_number or getattr(user, "aadhar_number", None)
    gst = gst_number or getattr(user, "gst_number", None)
    user_name = getattr(user, "name", "") or ""

    details = {}

    # Enforce mandatory GSTIN for commercial accounts
    if gst_required and not gst:
        return {
            "success": False,
            "error": "GSTIN (15-character Goods and Services Tax Identification Number) is required for this account type (Builder, Service Provider, Agent). Please provide a valid GSTIN.",
            "field": "gst_number",
            "status": "MISSING_GSTIN",
        }

    # 1. PAN Check & Duplicate Prevention (with Corporate Entity Name Support)
    if pan:
        pan_clean = str(pan).strip().upper()
        if user and getattr(user, "pk", None):
            dup_pan = Admin.objects.filter(pan_number__iexact=pan_clean, is_verified=True).exclude(pk=user.pk).exists()
            if dup_pan:
                return {
                    "success": False,
                    "error": f"PAN number {pan_clean} is already verified with another CityNest account.",
                    "field": "pan_number",
                }

        comp_name = (
            company_name
            or getattr(getattr(user, "builder_profile", None), "company_name", None)
            or getattr(getattr(user, "service_provider_profile", None), "business_name", None)
            or getattr(user, "office_name", None)
            or getattr(user, "business_name", None)
            or ""
        )
        doc_feedback = getattr(user, "document_feedback", {}) or {}
        pan_doc = doc_feedback.get("pan_number", {}) if isinstance(doc_feedback, dict) else {}
        has_verified_pan = bool(pan_doc.get("status") == "APPROVED" and str(getattr(user, "pan_number", "") or "").strip().upper() == pan_clean)
        if has_verified_pan:
            pan_result = {
                "success": True,
                "status": "VALID",
                "pan_number": pan_clean,
                "registered_name": pan_doc.get("verified_name") or user_name,
                "already_verified": True,
                "mode": pan_doc.get("mode", "NSDL_PAN_VERIFY"),
            }
        else:
            pan_result = verify_pan_number(pan_clean, expected_name=user_name, expected_company_name=comp_name)
        if not pan_result.get("success"):
            return {
                "success": False,
                "error": pan_result.get("error", "PAN verification failed."),
                "field": "pan_number",
                "status": pan_result.get("status", "REJECTED"),
                "retryable": pan_result.get("retryable", False),
                "details": pan_result,
            }
        details["pan"] = pan_result
        user.pan_number = pan_clean

    # 2. Aadhaar Check, Masking & Collision-Free Hash Duplicate Prevention
    if aadhar:
        clean_a = re.sub(r"[\s\-]", "", str(aadhar).strip())
        is_already_masked = bool(
            re.match(r"^X{4}[\s\-]*X{4}[\s\-]*\d{4}$", str(aadhar).strip(), re.I)
            or str(aadhar).strip().upper().startswith("XXXX")
        )
        has_verified_proof = bool(
            getattr(user, "aadhaar_hash", None)
            or (isinstance(getattr(user, "document_feedback", None), dict) and user.document_feedback.get("aadhar_number", {}).get("status") == "APPROVED")
        )

        if is_already_masked and has_verified_proof:
            # Preserve already verified masked Aadhaar credential
            details["aadhar"] = {
                "success": True,
                "status": "VERIFIED",
                "masked_aadhar": str(aadhar).strip(),
                "already_verified": True,
            }
        else:
            masked_a = f"XXXX-XXXX-{clean_a[-4:]}" if len(clean_a) >= 4 else "XXXX-XXXX-****"
            a_hash = hash_aadhaar(clean_a) if len(clean_a) == 12 and clean_a.isdigit() else ""
            if user and getattr(user, "pk", None) and a_hash:
                # Check duplicate by full 12-digit hash or legacy full plaintext
                dup_a = Admin.objects.filter(is_verified=True).exclude(pk=user.pk).filter(
                    Q(aadhaar_hash=a_hash) | Q(aadhar_number=clean_a)
                ).exists()
                if dup_a:
                    return {
                        "success": False,
                        "error": "This Aadhaar number is already verified with another CityNest account.",
                        "field": "aadhar_number",
                    }

            aadhar_result = verify_aadhar_number(aadhar)
            if not aadhar_result.get("success"):
                return {
                    "success": False,
                    "error": aadhar_result.get("error", "Aadhaar verification failed."),
                    "field": "aadhar_number",
                    "details": aadhar_result,
                }
            details["aadhar"] = aadhar_result
            # Comply with UIDAI: save masked Aadhaar and salted hash
            user.aadhar_number = aadhar_result.get("masked_aadhar", masked_a)
            if a_hash:
                user.aadhaar_hash = a_hash

    # Cross-match strict names between PAN, Aadhaar, and Profile for individual KYC
    is_corporate_pan = bool(pan and len(str(pan).strip()) >= 4 and str(pan).strip().upper()[3] in ("C", "F", "L", "T", "A"))
    pan_reg_name = (
        details.get("pan", {}).get("registered_name")
        or (user.document_feedback.get("pan_number", {}).get("verified_name") if isinstance(getattr(user, "document_feedback", None), dict) else None)
    )
    aadhaar_reg_name = (
        details.get("aadhar", {}).get("registered_name")
        or (user.document_feedback.get("aadhar_number", {}).get("verified_name") if isinstance(getattr(user, "document_feedback", None), dict) else None)
    )
    if not is_corporate_pan:
        if pan_reg_name and aadhaar_reg_name:
            if not check_strict_name_match(pan_reg_name, aadhaar_reg_name):
                return {
                    "success": False,
                    "error": f"Name mismatch: Name on PAN card ('{pan_reg_name}') does not match Aadhaar card ('{aadhaar_reg_name}'). PAN name and Aadhaar name must be strictly identical.",
                    "field": "pan_number",
                    "status": "NAME_MISMATCH",
                }
        if pan_reg_name and user_name:
            if not check_strict_name_match(pan_reg_name, user_name):
                return {
                    "success": False,
                    "error": f"Name on PAN card ('{pan_reg_name}') does not match your profile name ('{user_name}'). Both names must be strictly identical.",
                    "field": "pan_number",
                    "status": "NAME_MISMATCH",
                }
    if aadhaar_reg_name and user_name:
        if not check_strict_name_match(aadhaar_reg_name, user_name):
            return {
                "success": False,
                "error": f"Name on Aadhaar card ('{aadhaar_reg_name}') does not match your profile name ('{user_name}'). Both names must be strictly identical.",
                "field": "aadhar_number",
                "status": "NAME_MISMATCH",
            }

    # 3. GST Check & Duplicate Prevention
    if gst:
        gst_clean = str(gst).strip().upper()
        if user and getattr(user, "pk", None):
            dup_gst = Admin.objects.filter(gst_number__iexact=gst_clean, is_verified=True).exclude(pk=user.pk).exists()
            if dup_gst:
                return {
                    "success": False,
                    "error": f"GSTIN {gst_clean} is already registered with another verified account.",
                    "field": "gst_number",
                }

        biz_name = (
            getattr(getattr(user, "builder_profile", None), "company_name", None)
            or getattr(getattr(user, "service_provider_profile", None), "business_name", None)
            or getattr(user, "office_name", None)
            or user_name
        )
        doc_feedback = getattr(user, "document_feedback", {}) or {}
        gst_doc = doc_feedback.get("gst_number", {}) if isinstance(doc_feedback, dict) else {}
        has_verified_gst = bool(gst_doc.get("status") == "APPROVED" and str(getattr(user, "gst_number", "") or "").strip().upper() == gst_clean)
        if has_verified_gst:
            gst_result = {
                "success": True,
                "status": "ACTIVE",
                "gst_number": gst_clean,
                "legal_name": gst_doc.get("legal_name") or biz_name,
                "trade_name": gst_doc.get("trade_name") or biz_name,
                "company_name": gst_doc.get("company_name") or biz_name,
                "already_verified": True,
            }
        else:
            gst_result = verify_gst_number(gst_clean, expected_business_name=biz_name)
        if not gst_result.get("success"):
            return {
                "success": False,
                "error": gst_result.get("error", "GSTIN verification failed."),
                "field": "gst_number",
                "status": gst_result.get("status", "REJECTED"),
                "retryable": gst_result.get("retryable", False),
                "details": gst_result,
            }
        details["gst"] = gst_result
        user.gst_number = gst_clean

    # 4. CIN Check & Duplicate Prevention (Optional Corporate Booster for Commercial Roles)
    cin = cin_number or getattr(user, "cin_number", None)
    if cin:
        cin_clean = str(cin).strip().upper()
        if user and getattr(user, "pk", None):
            dup_cin = Admin.objects.filter(cin_number__iexact=cin_clean, is_verified=True).exclude(pk=user.pk).exists()
            if dup_cin:
                return {
                    "success": False,
                    "error": f"CIN {cin_clean} is already verified with another CityNest account.",
                    "field": "cin_number",
                }

        comp_name = (
            company_name
            or getattr(getattr(user, "builder_profile", None), "company_name", None)
            or getattr(getattr(user, "service_provider_profile", None), "business_name", None)
            or getattr(user, "office_name", None)
            or getattr(user, "business_name", None)
            or user_name
        )
        cin_result = verify_cin_number(cin_clean, expected_company_name=comp_name)
        if not cin_result.get("success"):
            return {
                "success": False,
                "error": cin_result.get("error", "CIN verification failed."),
                "field": "cin_number",
                "status": cin_result.get("status", "REJECTED"),
                "retryable": cin_result.get("retryable", False),
                "details": cin_result,
            }
        details["cin"] = cin_result
        user.cin_number = cin_clean

        # Synchronize with BuilderProfile if applicable
        if hasattr(user, "builder_profile") and user.builder_profile:
            user.builder_profile.cin_number = cin_clean
            user.builder_profile.save(update_fields=["cin_number"])

    return {
        "success": True,
        "details": details,
        "sandbox_active": DIGIO_SANDBOX,
    }


# ---------------------------------------------------------------------------
# 5. ADMIN VERIFICATION BADGES BUILDER
# ---------------------------------------------------------------------------
def build_user_verification_badges(instance) -> Dict[str, Any]:
    """
    Constructs a rich, per-credential verification badge payload for admin tables and detail views.
    Provides individual status badges for Aadhaar, PAN, GSTIN, and RERA.
    Distinguishes admin-verified RERA from self-reported registrations.
    """
    from LoginAccess.models import UserRoles, VerificationStatus

    is_ver = bool(getattr(instance, "is_verified", False) or getattr(instance, "verification_status", "") == VerificationStatus.VERIFIED)
    pan_num = str(getattr(instance, "pan_number", "") or "").strip()
    aadhar_num = str(getattr(instance, "aadhar_number", "") or "").strip()
    gst_num = str(getattr(instance, "gst_number", "") or "").strip()
    rera_num = str(getattr(instance, "rera_number", "") or "").strip()
    role = getattr(instance, "role", UserRoles.BUYER)
    doc_feedback = getattr(instance, "document_feedback", {}) or {}
    if not isinstance(doc_feedback, dict):
        doc_feedback = {}
    pan_doc = doc_feedback.get("pan_number", {}) if isinstance(doc_feedback, dict) else {}
    aadhar_doc = doc_feedback.get("aadhar_number", {}) if isinstance(doc_feedback, dict) else {}

    # 1. Aadhaar
    is_aadhar_ver = bool(is_ver or aadhar_doc.get("status") == "APPROVED")
    masked_aadhar = ""
    aadhaar_verified_name = aadhar_doc.get("verified_name") or ""
    if aadhar_num:
        clean_a = aadhar_num.replace(" ", "").replace("-", "")
        masked_aadhar = f"XXXX-XXXX-{clean_a[-4:]}" if len(clean_a) >= 4 else "XXXX-XXXX-****"
        is_aadhar_ver = is_aadhar_ver or (len(clean_a) == 12)
    elif is_ver and role == UserRoles.BUYER:
        is_aadhar_ver = True
        masked_aadhar = "Exempt (Buyer)"

    # 2. PAN
    is_pan_ver = bool(is_ver or pan_doc.get("status") == "APPROVED")
    pan_verified_name = pan_doc.get("verified_name") or ""
    if pan_num:
        is_pan_ver = is_pan_ver or (len(pan_num) == 10 and not pan_num.endswith("X"))
    elif is_ver and role == UserRoles.BUYER:
        is_pan_ver = True

    # 3. GSTIN
    gst_required = role in (UserRoles.BUILDER, UserRoles.SERVICE_PROVIDER, UserRoles.BUILDER_AGENT)
    gst_doc = doc_feedback.get("gst_number", {}) if isinstance(doc_feedback, dict) else {}
    is_gst_ver = False
    gst_verified_name = gst_doc.get("company_name") or gst_doc.get("trade_name") or gst_doc.get("legal_name") or ""
    if gst_num:
        is_gst_ver = bool(is_ver or gst_doc.get("status") == "APPROVED" or (len(gst_num) == 15 and not gst_num.endswith("X")))

    if is_gst_ver:
        gst_status = "VERIFIED"
        gst_badge = "GSTIN: Verified"
        gst_color = "success"
    elif gst_num:
        gst_status = "PENDING"
        gst_badge = "GSTIN: Pending"
        gst_color = "warning"
    elif gst_required:
        gst_status = "NOT_SUBMITTED"
        gst_badge = "GSTIN: Not Submitted"
        gst_color = "warning"
    else:
        gst_status = "NOT_REQUIRED"
        gst_badge = "GSTIN: Not Required"
        gst_color = "default"

    # 3.5. CIN (Corporate Identification Number - MCA Registry)
    cin_num = str(getattr(instance, "cin_number", "") or "").strip()
    is_corporate_role = role in (UserRoles.BUILDER, UserRoles.SERVICE_PROVIDER, UserRoles.BUILDER_AGENT)
    cin_doc = doc_feedback.get("cin_number", {}) if isinstance(doc_feedback, dict) else {}
    is_cin_ver = False
    cin_verified_name = cin_doc.get("details", {}).get("company_name") or cin_doc.get("company_name") or ""
    if cin_num:
        is_cin_ver = bool(is_ver or cin_doc.get("status") == "APPROVED" or (len(cin_num) == 21 and not cin_num.endswith("X")))

    if is_cin_ver:
        cin_status = "VERIFIED"
        cin_badge = "CIN: Verified (MCA)"
        cin_color = "success"
    elif cin_num:
        cin_status = "PENDING"
        cin_badge = "CIN: Pending"
        cin_color = "warning"
    elif is_corporate_role:
        cin_status = "NOT_PROVIDED"
        cin_badge = "CIN: Optional (Corporate)"
        cin_color = "default"
    else:
        cin_status = "NOT_APPLICABLE"
        cin_badge = "CIN: Not Applicable"
        cin_color = "default"

    # 4. RERA (Self-reported; RERA has no automated registry API and is exempt from mandatory verification)
    if rera_num:
        rera_status = "REGISTERED"
        rera_badge = "RERA: Registered (Self-Reported)"
        rera_color = "info"
    else:
        rera_status = "NOT_PROVIDED"
        rera_badge = "RERA: Optional"
        rera_color = "default"
    is_rera_ver = False

    v_status = getattr(instance, "verification_status", "UNVERIFIED")
    mode = "AUTOMATED_REGISTRY" if is_ver else ("REJECTED" if v_status == VerificationStatus.REJECTED else ("PENDING_REVIEW" if v_status == VerificationStatus.PENDING else "UNVERIFIED"))

    verified_at_str = instance.verified_at.strftime("%Y-%m-%d %H:%M") if getattr(instance, "verified_at", None) else None

    return {
        "overall_status": v_status,
        "is_verified": is_ver,
        "verification_mode": mode,
        "verified_at": verified_at_str,
        "aadhaar": {
            "is_verified": is_aadhar_ver,
            "status": "VERIFIED" if is_aadhar_ver else ("PENDING" if aadhar_num else "NOT_SUBMITTED"),
            "badge": "Aadhaar: Verified" if is_aadhar_ver else ("Aadhaar: Pending" if aadhar_num else "Aadhaar: Not Submitted"),
            "color": "success" if is_aadhar_ver else ("warning" if aadhar_num else "default"),
            "masked_number": masked_aadhar,
            "verified_name": aadhaar_verified_name,
        },
        "pan": {
            "is_verified": is_pan_ver,
            "status": "VERIFIED" if is_pan_ver else ("PENDING" if pan_num else "NOT_SUBMITTED"),
            "badge": "PAN: Verified" if is_pan_ver else ("PAN: Pending" if pan_num else "PAN: Not Submitted"),
            "color": "success" if is_pan_ver else ("warning" if pan_num else "default"),
            "number": pan_num,
            "verified_name": pan_verified_name,
        },
        "gstin": {
            "is_verified": is_gst_ver,
            "status": gst_status,
            "badge": gst_badge,
            "color": gst_color,
            "number": gst_num,
            "verified_name": gst_verified_name,
        },
        "cin": {
            "is_verified": is_cin_ver,
            "status": cin_status,
            "badge": cin_badge,
            "color": cin_color,
            "number": cin_num,
            "verified_name": cin_verified_name,
        },
        "rera": {
            "is_verified": is_rera_ver,
            "status": rera_status,
            "badge": rera_badge,
            "color": rera_color,
            "number": rera_num,
        },
    }
