"""المستخدمون — AICompanyOS native Streamlit page."""
from core.page_views import get_company, render_page
from pages.users_page import show_users_page


render_page(get_company(), show_users_page)
