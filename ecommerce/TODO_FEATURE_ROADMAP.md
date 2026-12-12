# E-commerce portfolio upgrade roadmap

## Phase 0 — Safety
- [ ] Understand existing backend routes, models, and templates (done partially).
- [ ] Add features without changing models/schema/existing URL patterns.

## Feature 1 — Product Search with live suggestions
- [x] Update `catalog/views.py` to return JSON suggestions for AJAX requests to `/products/`.
- [x] Update `templates/catalog/product_list.html` to render a dropdown and call suggestions via fetch.
- [x] Run `python manage.py check`.
- [x] Backend smoke: suggestions endpoint returns JSON for AJAX.
- [ ] Manual smoke: suggestions appear and clicking suggestion navigates to product detail.


