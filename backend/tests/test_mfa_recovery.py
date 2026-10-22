"""The recovery-code payload contains no stored plaintext and is single-account scoped."""
from mfa_recovery import RECOVERY_CODE_COUNT, generate_recovery_codes, normalize_recovery_code, recovery_code_hash


def test_generated_recovery_codes_are_unique_formatted_and_normalizable():
    codes = generate_recovery_codes()
    assert len(codes) == RECOVERY_CODE_COUNT
    assert len(set(codes)) == RECOVERY_CODE_COUNT
    assert all(len(code.split("-")) == 4 and all(len(group) == 6 for group in code.split("-")) for code in codes)
    assert all(normalize_recovery_code(code) == code.replace("-", "") for code in codes)
    assert all(normalize_recovery_code(code.lower().replace("-", " ")) for code in codes)


def test_recovery_code_hash_is_deterministic_user_scoped_and_never_plaintext():
    code = generate_recovery_codes(1)[0]
    hashed = recovery_code_hash("user-a", code)
    assert hashed == recovery_code_hash("user-a", code.lower())
    assert hashed != recovery_code_hash("user-b", code)
    assert len(hashed) == 64 and hashed != code


def test_normalization_rejects_malformed_codes():
    assert normalize_recovery_code(None) is None
    assert normalize_recovery_code("ABC") is None
    assert normalize_recovery_code("G" * 24) is None
    assert recovery_code_hash("user-a", "G" * 24) is None
