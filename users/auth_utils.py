from django.contrib.auth import get_user_model

User = get_user_model()


def should_never_lockout_staff(request):
    """
    EN: Never exempt staff accounts from brute-force lockout protection.
    FA: هرگز حساب‌های کارمندان را از محافظت قفل شدن در برابر حملات brute-force مستثنی نمی‌کند.
    """
    return False
