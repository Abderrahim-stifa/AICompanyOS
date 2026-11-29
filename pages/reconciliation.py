"""التسوية البنكية — AICompanyOS native Streamlit page."""
from core.page_views import get_company, render_page
from pages.reconciliation_page import show_reconciliation_page


render_page(get_company(), show_reconciliation_page)
