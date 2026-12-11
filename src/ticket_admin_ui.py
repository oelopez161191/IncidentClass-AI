import MySQLdb
import streamlit as st

from src.ticket_auth import REQUESTER, SUPPORT


def show_administration(admin, actor):
    accounts, categories = st.tabs(["Cuentas", "Categorías"])
    with accounts:
        show_accounts(admin, actor)
    with categories:
        show_categories(admin, actor)


def show_accounts(admin, actor):
    credentials = st.session_state.pop("ticket_temporary_credentials", None)
    if credentials:
        email, password = credentials
        st.success(f"Contraseña temporal generada para {email}.")
        st.code(password, language=None)
        st.caption("Entrégala al titular por un canal privado. Deberá cambiarla al iniciar sesión.")
    with st.form("add-account"):
        email = st.text_input("Correo corporativo", max_chars=254, placeholder="nombre@empresa.com")
        roles = {REQUESTER: "Usuario", SUPPORT: "Soporte"}
        role = st.selectbox("Perfil", tuple(roles), format_func=roles.get)
        create = st.form_submit_button("Crear cuenta")
    try:
        if create:
            password = admin.create_account(actor, email, role)
            st.session_state["ticket_temporary_credentials"] = (email.strip().lower(), password)
            st.rerun()
        accounts = admin.accounts(actor)
    except ValueError as error:
        st.warning(str(error))
        return
    except MySQLdb.IntegrityError:
        st.warning("Ya existe una cuenta con ese correo.")
        return
    except MySQLdb.Error:
        st.error("No se pudo consultar o crear la cuenta en MySQL.")
        return
    notice = st.session_state.pop("ticket_admin_notice", None)
    if notice:
        st.info(notice)
    if not accounts:
        return
    labels = {item.id: item for item in accounts}
    account_id = st.selectbox(
        "Cuenta para administrar", tuple(labels), index=None,
        format_func=lambda value: (
            f"{labels[value].email} · {roles[labels[value].role]} · "
            f"{'Activa' if labels[value].active else 'Desactivada'}"
        ),
    )
    if account_id is None:
        return
    account = labels[account_id]
    if account.manager:
        st.caption("Cuenta administradora del sistema.")
        return
    with st.form(f"account-actions-{account.id}"):
        change = st.form_submit_button("Desactivar cuenta" if account.active else "Reactivar cuenta")
        reset = st.form_submit_button("Generar contraseña temporal", disabled=not account.active)
    try:
        if change:
            updated = admin.update_account(actor, account, not account.active)
            st.session_state["ticket_admin_notice"] = (
                "Estado de cuenta actualizado." if updated else "La cuenta ya cambió en otra sesión."
            )
            st.rerun()
        if reset:
            password = admin.reset_password(actor, account)
            if password:
                st.session_state["ticket_temporary_credentials"] = (account.email, password)
            else:
                st.session_state["ticket_admin_notice"] = "La cuenta ya cambió en otra sesión."
            st.rerun()
    except MySQLdb.Error:
        st.error("No se pudo actualizar la cuenta en MySQL.")


def show_categories(admin, actor):
    with st.form("add-category"):
        name = st.text_input("Nombre de la nueva categoría", max_chars=60)
        create = st.form_submit_button("Crear categoría")
    try:
        if create:
            admin.create_category(actor, name)
            st.session_state["ticket_category_notice"] = "Categoría creada."
            st.rerun()
        categories = {category.id: category for category in admin.categories(actor)}
    except ValueError as error:
        st.warning(str(error))
        return
    except MySQLdb.IntegrityError:
        st.warning("Ya existe una categoría con ese nombre.")
        return
    except MySQLdb.Error:
        st.error("No se pudo cargar o modificar el catálogo de MySQL.")
        return
    notice = st.session_state.pop("ticket_category_notice", None)
    if notice:
        st.info(notice)
    category_id = st.selectbox(
        "Categoría para editar", tuple(categories), index=None,
        format_func=lambda value: (
            f"{categories[value].name} · {'Activa' if categories[value].active else 'Inactiva'}"
        ),
    )
    if category_id is None:
        return
    category = categories[category_id]
    if category.model_category:
        st.caption(f"Predicción del modelo asociada: {category.model_category}.")
    if category.fallback:
        st.caption("Área de revisión para predicciones inciertas o categorías inactivas.")
    with st.form(f"edit-category-{category.id}-{category.active}-{category.name}"):
        name = st.text_input("Nombre visible", value=category.name, max_chars=60)
        active = st.checkbox("Disponible para asignar", value=bool(category.active), disabled=bool(category.fallback))
        save = st.form_submit_button("Guardar categoría")
    if not save:
        return
    if (name, active) == (category.name, category.active):
        st.info("La categoría ya tiene esos valores.")
        return
    try:
        updated = admin.update_category(actor, category, name, active)
    except ValueError as error:
        st.warning(str(error))
    except MySQLdb.IntegrityError:
        st.warning("Ya existe una categoría con ese nombre.")
    except MySQLdb.Error:
        st.error("No se pudo actualizar el catálogo en MySQL.")
    else:
        st.session_state["ticket_category_notice"] = (
            "Categoría actualizada." if updated else "El catálogo ya cambió en otra sesión."
        )
        st.rerun()
