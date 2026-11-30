"""طابور المهام — AICompanyOS native Streamlit page."""
from core.page_views import get_company, render_page
from pages.intake_page import show_intake_page


render_page(get_company(), show_intake_page)
