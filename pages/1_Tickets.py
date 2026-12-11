import time

import MySQLdb
import streamlit as st

from src.classifier import MAX_LENGTH, load_model
from src.mysql_ticket_admin import MySQLTicketAdmin
from src.mysql_ticket_auth import MySQLAuthRepository
from src.mysql_tickets import MySQLSettings, MySQLTicketRepository
from src.settings import MODEL
from src.streamlit_priority import priority_badge, priority_label
from src.streamlit_severity import severity_model_for_app
from src.ticket_admin import TicketAdministration
from src.ticket_admin_ui import show_administration
from src.ticket_auth import MAX_PASSWORD, REQUESTER, SUPPORT, AuthService, Principal, hash_password
from src.tickets import OPEN, PRIORITIES, TRANSITIONS, TicketService

DATABASE_ERROR = "No se pudo acceder a MySQL. Comprueba que el servicio local esté iniciado."
SESSION_SECONDS = 30 * 60


@st.cache_resource(show_spinner=False)
def cached_model(revision):
    return load_model()


def show_login(auth: AuthService):
    with st.form("ticket_login", clear_on_submit=True):
        email = st.text_input("Correo corporativo", max_chars=254, placeholder="nombre@empresa.com")
        password = st.text_input("Contraseña", type="password", max_chars=MAX_PASSWORD)
        submitted = st.form_submit_button("Iniciar sesión", type="primary")
    if not submitted:
        return
    try:
        actor = auth.login(email, password)
    except MySQLdb.Error:
        st.error("No se pudo iniciar sesión. Comprueba la configuración local de MySQL.")
        return
    if actor is None:
        st.warning("No se pudo iniciar sesión. Revisa el correo y la contraseña.")
        return
    st.session_state["ticket_session"] = (actor, time.monotonic())
    st.rerun()


def close_session():
    for key in ("ticket_session", "ticket_status_notice", "ticket_temporary_credentials",
                "ticket_admin_notice", "ticket_category_notice", "ticket_analysis", "ticket_draft_text",
                "new_ticket_notice"):
        st.session_state.pop(key, None)


def active_session(repository: MySQLAuthRepository) -> Principal | None:
    session = st.session_state.get("ticket_session")
    if session is None:
        return None
    actor, last_seen = session
    now = time.monotonic()
    if now - last_seen >= SESSION_SECONDS:
        close_session()
        st.info("La sesión caducó por inactividad.")
        return None
    current = repository.resume(actor)
    if current is None:
        close_session()
        st.info("Vuelve a iniciar sesión.")
        return None
    st.session_state["ticket_session"] = (current, now)
    return current


def show_password_change(repository: MySQLAuthRepository, actor: Principal):
    st.subheader("Cambia tu contraseña temporal")
    with st.form("replace-temporary-password", clear_on_submit=True):
        password = st.text_input("Contraseña nueva", type="password", max_chars=MAX_PASSWORD)
        confirmation = st.text_input("Confirma la contraseña nueva", type="password", max_chars=MAX_PASSWORD)
        submitted = st.form_submit_button("Guardar contraseña")
    if not submitted:
        return
    if password != confirmation:
        st.warning("Las contraseñas no coinciden.")
        return
    try:
        updated = repository.replace_temporary_password(actor, hash_password(password))
    except ValueError as error:
        st.warning(str(error))
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
    else:
        close_session()
        st.session_state["ticket_login_message"] = (
            "Contraseña actualizada. Inicia sesión con tu nueva contraseña." if updated else "Vuelve a iniciar sesión."
        )
        st.rerun()


def show_create(service: TicketService, actor: Principal):
    notice = st.session_state.pop("new_ticket_notice", None)
    if notice:
        st.success(notice)
    analysis = st.session_state.get("ticket_analysis")
    if analysis is None:
        show_analyze(service, actor)
        return
    st.text(analysis.description)
    st.caption(f"Categoría sugerida: {analysis.category} · {analysis.probability:.1%}")
    if analysis.requires_review:
        st.caption("La categoría sugerida requiere revisión.")
    severity = analysis.severity
    if severity:
        st.markdown(f"**Gravedad sugerida** {priority_badge(severity.level)} · {severity.probability:.1%}")
        if severity.requires_review:
            st.warning("La estimación de gravedad es incierta. Verifica el impacto antes de elegir la prioridad.")
    else:
        st.info("El modelo de gravedad no está disponible. Selecciona la prioridad según el impacto.")
    if st.button("Editar descripción"):
        st.session_state.pop("ticket_analysis", None)
        st.rerun()
    suggested_index = None
    if severity and not severity.requires_review and not analysis.requires_review:
        suggested_index = tuple(PRIORITIES).index(severity.level)
    with st.form("confirm_ticket"):
        priority = st.selectbox(
            "Prioridad del ticket",
            options=tuple(PRIORITIES),
            index=suggested_index,
            placeholder="Selecciona según el impacto",
            format_func=lambda value: f"{priority_label(value)} · {PRIORITIES[value].definition}",
        )
        submitted = st.form_submit_button("Crear y asignar ticket", type="primary")
    if not submitted:
        return
    try:
        ticket_id, incident = service.create_from_analysis(actor, analysis, priority)
    except ValueError as error:
        st.warning(str(error))
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
    except RuntimeError as error:
        st.error(str(error))
    else:
        st.session_state.pop("ticket_analysis", None)
        st.session_state.pop("ticket_draft_text", None)
        st.session_state["new_ticket_notice"] = f"Ticket #{ticket_id} asignado a {incident.assignment}."
        st.rerun()


def show_analyze(service: TicketService, actor: Principal):
    with st.form("analyze_ticket"):
        description = st.text_area(
            "Descripción del incidente", max_chars=MAX_LENGTH, height=155,
            value=st.session_state.get("ticket_draft_text", ""),
        )
        st.caption("Indica a quién afecta, qué tareas se detuvieron y si hay una alternativa. Omite datos sensibles.")
        submitted = st.form_submit_button("Analizar incidente", type="primary")
    if not submitted:
        return
    try:
        info = MODEL.stat()
        model = cached_model((info.st_mtime_ns, info.st_size))
    except Exception:
        st.error("El modelo de categorías no está disponible. Ejecuta `python -m src.train`.")
        return
    try:
        analysis = service.analyze(actor, model, description, severity_model_for_app())
    except (ValueError, RuntimeError) as error:
        st.warning(str(error))
        return
    st.session_state["ticket_draft_text"] = analysis.description
    st.session_state["ticket_analysis"] = analysis
    st.rerun()


def show_queue(service: TicketService, actor: Principal, admin: TicketAdministration):
    notice = st.session_state.pop("ticket_status_notice", None)
    if notice:
        if notice[0]:
            st.success(notice[1])
        else:
            st.warning(notice[1])
    status = st.selectbox(
        "Estado", options=(None, OPEN, "En curso", "Resuelto"),
        format_func=lambda value: value or "Todos", index=1 if actor.role == SUPPORT else 0,
    )
    try:
        tickets = service.list_recent(actor, status)
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
        return
    if not tickets:
        st.info("No hay tickets en esta vista.")
        return
    st.caption("Hasta 100 tickets, ordenados por prioridad y antigüedad.")
    by_id = {ticket.id: ticket for ticket in tickets}
    selected = st.selectbox(
        "Ticket", tuple(by_id), index=0,
        format_func=lambda value: (
            f"#{value} · {priority_label(by_id[value].incident.priority)} · {by_id[value].assignment}"
        ),
    )
    ticket = by_id[selected]
    incident = ticket.incident
    st.markdown(f"**Prioridad confirmada** {priority_badge(incident.priority)}")
    st.text(incident.description)
    st.caption(
        f"{ticket.status} · {ticket.created_at:%d/%m/%Y %H:%M} · "
        f"Sugerencia de IA: {incident.suggested_category} {incident.probability:.1%}"
    )
    if incident.requires_review:
        st.caption("El modelo marcó la sugerencia inicial para revisión manual.")
    if actor.role == SUPPORT:
        show_support_actions(service, actor, ticket, admin)
    show_history(service, actor, ticket.id)


def show_support_actions(service, actor, ticket, admin):
    try:
        categories = {
            category.id: category.name for category in admin.categories(actor)
            if category.active and category.id != ticket.category_id
        }
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
        return
    next_status = TRANSITIONS[ticket.status][0]
    change = st.button(f"Cambiar a {next_status.lower()}", key=f"ticket-status-{ticket.id}")
    with st.form(f"reassign-{ticket.id}"):
        area = st.selectbox(
            "Nueva área", tuple(categories), index=None, format_func=categories.get,
            placeholder="Selecciona un área", key=f"new-area-{ticket.id}-{ticket.category_id}",
        )
        reassign = st.form_submit_button("Reasignar ticket")
    if not change and not reassign:
        return
    try:
        if change:
            updated = service.change_status(actor, ticket.id, ticket.status, next_status)
            message = f"Ticket #{ticket.id} actualizado a {next_status.lower()}."
        else:
            updated = service.reassign(actor, ticket, area)
            message = f"Ticket #{ticket.id} reasignado a {categories[area]}."
    except ValueError as error:
        st.warning(str(error))
        return
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
        return
    st.session_state["ticket_status_notice"] = (
        updated, message if updated else f"El ticket #{ticket.id} ya cambió en otra sesión."
    )
    st.rerun()


def show_history(service, actor, ticket_id):
    st.subheader("Historial")
    with st.form(f"ticket-comment-{ticket_id}", clear_on_submit=True):
        comment = st.text_area("Comentario visible para el solicitante y soporte", max_chars=1500)
        submitted = st.form_submit_button("Agregar comentario")
    try:
        if submitted:
            if service.comment(actor, ticket_id, comment):
                st.success("Comentario agregado.")
            else:
                st.warning("El ticket ya no está disponible.")
        events = service.history(actor, ticket_id)
    except ValueError as error:
        st.warning(str(error))
        events = []
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
        return
    labels = {
        "importado": "Registro anterior", "creado": "Ticket creado", "estado": "Cambio de estado",
        "reasignado": "Reasignación", "comentario": "Comentario",
    }
    for event in events:
        st.caption(f"{event.created_at:%d/%m/%Y %H:%M} · {labels[event.event]} · {event.actor or 'Sistema'}")
        st.text(event.detail)


def main():
    st.set_page_config(page_title="Tickets · IncidentClass AI", layout="wide")
    st.title("Tickets de soporte")
    st.caption("IncidentClass AI")
    try:
        configuration = st.secrets["tickets_mysql"]
        settings = MySQLSettings(
            user=configuration["user"], password=configuration["password"],
            database=configuration.get("database", "incidentclass_ai"),
            port=int(configuration.get("port", 3306)),
        )
    except (FileNotFoundError, KeyError, ValueError, TypeError):
        st.info("Configura la base local con `python -m src.setup_tickets`.")
        return
    auth_repository = MySQLAuthRepository(settings.connect)
    try:
        actor = active_session(auth_repository)
    except MySQLdb.Error:
        st.error(DATABASE_ERROR)
        return
    if actor is None:
        message = st.session_state.pop("ticket_login_message", None)
        if message:
            st.success(message)
        show_login(AuthService(auth_repository))
        return
    label, action = st.columns([4, 1])
    label.text(f"{'Soporte' if actor.role == SUPPORT else 'Usuario'} · {actor.email}")
    if action.button("Cerrar sesión"):
        close_session()
        st.rerun()
    if actor.must_change_password:
        show_password_change(auth_repository, actor)
        return
    service = TicketService(MySQLTicketRepository(settings.connect))
    admin = TicketAdministration(MySQLTicketAdmin(settings.connect))
    if actor.role == SUPPORT:
        if actor.manager:
            queue, options = st.tabs(["Bandeja de atención", "Administración"])
            with queue:
                show_queue(service, actor, admin)
            with options:
                show_administration(admin, actor)
        else:
            st.subheader("Bandeja de atención")
            show_queue(service, actor, admin)
    else:
        create, queue = st.tabs(["Nuevo ticket", "Mis tickets"])
        with create:
            show_create(service, actor)
        with queue:
            show_queue(service, actor, admin)


if __name__ == "__main__":
    main()
