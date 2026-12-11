from .models import ShopSettings


def shop(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {"shop": ShopSettings.load()}
