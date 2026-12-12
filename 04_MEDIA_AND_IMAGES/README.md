# Media and images

[Cartify file guide](../CARTIFY_FILE_GUIDE.md)

- [ecommerce/media/](../ecommerce/media/). Uploaded media root
- [ecommerce/media/products/](../ecommerce/media/products/). Existing uploads for product and alternate images
- [ecommerce/static/images/](../ecommerce/static/images/). Storefront hero images and other bundled artwork
- [ecommerce/templates/base.html](../ecommerce/templates/base.html). Shared icons and Font Awesome stylesheet reference
- [ecommerce/catalog/models.py](../ecommerce/catalog/models.py). Product and category image upload paths
- [ecommerce/order_tracking/models.py](../ecommerce/order_tracking/models.py). Delivery agent photo upload path
- [ecommerce/users/models.py](../ecommerce/users/models.py). User model and profile fields

Uploads for categories and delivery agents use the paths defined by their models.
Their folders can appear under the media root when files are uploaded. The user
model currently has no profile image field. Keep uploaded filenames and relative
paths intact because database records can reference them.
