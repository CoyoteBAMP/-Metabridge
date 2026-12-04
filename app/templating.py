from datetime import datetime, timedelta, timezone
from fastapi.templating import Jinja2Templates

class _Templates(Jinja2Templates):
    """Acepta la forma vieja TemplateResponse("vista.html", {"request": request, ...})
    que usan todas las rutas y la traduce a la nueva TemplateResponse(request, "vista.html", ...),
    así Starlette deja de lanzar DeprecationWarning sin tocar cada llamada."""

    def TemplateResponse(self, *args, **kwargs):
        if args and isinstance(args[0], str):
            name, context, *rest = args
            return super().TemplateResponse(context["request"], name, context, *rest, **kwargs)
        return super().TemplateResponse(*args, **kwargs)


templates = _Templates(directory="templates")


def _asset_version() -> str:
    """Cambia cada vez que se recompila el CSS, para que el navegador no use una copia vieja."""
    import os
    try:
        return str(int(os.path.getmtime("static/css/app.css")))
    except OSError:
        return "0"


templates.env.globals["asset_version"] = _asset_version()


def _humanize_time(dt) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = datetime.now(timezone.utc) - dt
    s = int(diff.total_seconds())
    if s < 60:
        return "hace unos segundos"
    if s < 3600:
        m = s // 60
        return f"hace {m} {'minuto' if m == 1 else 'minutos'}"
    if s < 86400:
        h = s // 3600
        return f"hace {h} {'hora' if h == 1 else 'horas'}"
    if s < 604800:
        d = s // 86400
        return f"hace {d} {'día' if d == 1 else 'días'}"
    return dt.strftime("%d/%m/%Y")


def _format_number(n) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


_MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
           "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _day_label(dt) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    today = datetime.now(timezone.utc).date()
    d = dt.date()
    if d == today:
        return "Hoy"
    if d == today - timedelta(days=1):
        return "Ayer"
    label = f"{d.day} de {_MONTHS[d.month - 1]}"
    if d.year != today.year:
        label += f" de {d.year}"
    return label


templates.env.filters["humanize"] = _humanize_time
templates.env.filters["format_number"] = _format_number
templates.env.filters["day_label"] = _day_label
