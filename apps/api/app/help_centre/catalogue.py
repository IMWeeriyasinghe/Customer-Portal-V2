"""Category order and labels, and the assembled article list."""
from app.help_centre.articles import access, core, customer, guides, management, operations
from app.help_centre.types import Article

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("getting-started", "Getting Started"),
    ("dashboard", "Dashboard"),
    ("team", "Assigned Team"),
    ("leave", "Leave"),
    ("calendar", "Calendar"),
    ("client-services", "Client Services"),
    ("merchandise", "Merchandise"),
    ("whats-new", "What's New & Tours"),
    ("management-access", "Management: Access"),
    ("management-team", "Management: Teams & Preassignments"),
    ("management-invitations", "Management: Invitations"),
    ("management-content", "Management: Content & Documents"),
    ("management-merchandise", "Management: Merchandise"),
    ("management-operations", "Management: Operations & Audit"),
    ("workflows", "Step-by-step Workflows"),
    ("troubleshooting", "Troubleshooting"),
)
CATEGORY_LABELS: dict[str, str] = dict(CATEGORIES)

ARTICLES: tuple[Article, ...] = (
    *guides.ARTICLES, *core.ARTICLES, *customer.ARTICLES, *access.ARTICLES, *management.ARTICLES,
    *operations.ARTICLES,
)
