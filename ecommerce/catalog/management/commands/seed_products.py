import os
import django
import json
from decimal import Decimal
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from catalog.models import Product, Category
from django.utils.text import slugify

class Command(BaseCommand):
    help = 'Populate database with 50 realistic products across categories'

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING('Starting product population...'))
        
        # Product data
        products_data = {
            'Electronics': [
                {'name': 'Wireless Bluetooth Headphones', 'price': 4999, 'compare_price': 7999, 'stock': 25},
                {'name': 'USB-C Fast Charging Cable 2m', 'price': 899, 'compare_price': 1499, 'stock': 100},
                {'name': 'Portable Power Bank 20000mAh', 'price': 2499, 'compare_price': 3999, 'stock': 40},
                {'name': '4K Webcam with Microphone', 'price': 5999, 'compare_price': 8999, 'stock': 15},
                {'name': 'Smart LED Desk Lamp', 'price': 3499, 'compare_price': 5499, 'stock': 30},
                {'name': 'Wireless Mouse & Keyboard Set', 'price': 1999, 'compare_price': 3499, 'stock': 50},
                {'name': 'Monitor Stand with USB Hub', 'price': 2999, 'compare_price': 4499, 'stock': 20},
                {'name': 'External SSD 1TB', 'price': 8999, 'compare_price': 12999, 'stock': 18},
                {'name': 'HDMI 2.1 Cable 2m', 'price': 1299, 'compare_price': 1999, 'stock': 80},
                {'name': 'USB 3.0 Hub 7-Port', 'price': 1699, 'compare_price': 2499, 'stock': 35},
            ],
            'Fashion': [
                {'name': 'Premium Cotton T-Shirt', 'price': 799, 'compare_price': 1299, 'stock': 60},
                {'name': 'Casual Denim Jeans', 'price': 1999, 'compare_price': 3499, 'stock': 45},
                {'name': 'Wool Winter Jacket', 'price': 5999, 'compare_price': 9999, 'stock': 20},
                {'name': 'Leather Messenger Bag', 'price': 4999, 'compare_price': 7999, 'stock': 15},
                {'name': 'Sports Running Shoes', 'price': 3499, 'compare_price': 5999, 'stock': 35},
                {'name': 'Casual Sneakers White', 'price': 2499, 'compare_price': 3999, 'stock': 50},
                {'name': 'Formal Business Shoes', 'price': 3999, 'compare_price': 6499, 'stock': 25},
                {'name': 'Cotton Casual Shirt', 'price': 1299, 'compare_price': 1999, 'stock': 70},
                {'name': 'Summer Shorts', 'price': 999, 'compare_price': 1599, 'stock': 55},
                {'name': 'Chinos Trousers Beige', 'price': 1699, 'compare_price': 2699, 'stock': 40},
            ],
            'Home & Kitchen': [
                {'name': 'Stainless Steel Knife Set', 'price': 2999, 'compare_price': 4999, 'stock': 30},
                {'name': 'Non-stick Cookware Set 5pc', 'price': 4499, 'compare_price': 6999, 'stock': 20},
                {'name': 'Electric Kettle 1.8L', 'price': 1299, 'compare_price': 1999, 'stock': 50},
                {'name': 'Coffee Maker with Grinder', 'price': 3999, 'compare_price': 5999, 'stock': 25},
                {'name': 'Microwave Oven 25L', 'price': 5999, 'compare_price': 8999, 'stock': 12},
                {'name': 'Blender 1000W', 'price': 2499, 'compare_price': 3999, 'stock': 35},
                {'name': 'Toaster 4-Slice', 'price': 1999, 'compare_price': 2999, 'stock': 40},
                {'name': 'Air Fryer 4.5L', 'price': 5499, 'compare_price': 7999, 'stock': 18},
                {'name': 'Dish Drying Rack', 'price': 799, 'compare_price': 1299, 'stock': 60},
                {'name': 'Glass Food Storage Containers', 'price': 1499, 'compare_price': 2299, 'stock': 55},
            ],
            'Sports & Outdoors': [
                {'name': 'Yoga Mat Premium 6mm', 'price': 1999, 'compare_price': 2999, 'stock': 50},
                {'name': 'Dumbbell Set 20kg', 'price': 3499, 'compare_price': 4999, 'stock': 25},
                {'name': 'Resistance Bands Set', 'price': 799, 'compare_price': 1299, 'stock': 80},
                {'name': 'Gym Bag with Shoe Compartment', 'price': 1699, 'compare_price': 2499, 'stock': 40},
                {'name': 'Water Bottle Stainless Steel', 'price': 999, 'compare_price': 1599, 'stock': 100},
                {'name': 'Bicycle Helmet Safety', 'price': 1299, 'compare_price': 1999, 'stock': 45},
                {'name': 'Camping Tent 4-Person', 'price': 4999, 'compare_price': 7999, 'stock': 15},
                {'name': 'Sleeping Bag Warm', 'price': 2999, 'compare_price': 4499, 'stock': 20},
                {'name': 'Hiking Backpack 50L', 'price': 3999, 'compare_price': 5999, 'stock': 18},
                {'name': 'Exercise Mat Folding', 'price': 1499, 'compare_price': 2299, 'stock': 35},
            ],
            'Books & Media': [
                {'name': 'Python Programming Guide', 'price': 599, 'compare_price': 999, 'stock': 40},
                {'name': 'Web Development Handbook', 'price': 699, 'compare_price': 1099, 'stock': 35},
                {'name': 'Business Strategy Book', 'price': 649, 'compare_price': 999, 'stock': 30},
                {'name': 'Fiction Novel Bestseller', 'price': 399, 'compare_price': 699, 'stock': 60},
                {'name': 'Science & Technology Guide', 'price': 549, 'compare_price': 899, 'stock': 25},
                {'name': 'Cookbook Italian Recipes', 'price': 499, 'compare_price': 799, 'stock': 45},
                {'name': 'Travel Guide Europe', 'price': 579, 'compare_price': 899, 'stock': 35},
                {'name': 'Self-Help Personal Growth', 'price': 449, 'compare_price': 749, 'stock': 50},
                {'name': 'Biography Autobiography', 'price': 529, 'compare_price': 849, 'stock': 28},
                {'name': 'Children Book Series Set', 'price': 1299, 'compare_price': 1999, 'stock': 40},
            ],
        }

        # Create categories and products
        for category_name, products in products_data.items():
            # Create category
            category, created = Category.objects.get_or_create(
                name=category_name,
                defaults={'slug': slugify(category_name), 'description': f'{category_name} products'}
            )
            
            if created:
                self.stdout.write(self.style.SUCCESS(f'✓ Created category: {category_name}'))
            
            # Create products in this category
            for product_data in products:
                # Check if product exists
                if Product.objects.filter(name=product_data['name']).exists():
                    self.stdout.write(f'  ⚠ Product already exists: {product_data["name"]}')
                    continue
                
                # Generate placeholder image
                image_file = self.generate_placeholder_image(product_data['name'])
                
                # Create product
                product = Product.objects.create(
                    name=product_data['name'],
                    slug=slugify(product_data['name']),
                    category=category,
                    description=f'High-quality {product_data["name"].lower()} with premium features and excellent durability. Perfect for everyday use.',
                    price=Decimal(str(product_data['price'])),
                    compare_price=Decimal(str(product_data['compare_price'])),
                    stock=product_data['stock'],
                    is_active=True,
                    is_featured=(products.index(product_data) < 3)  # First 3 products are featured
                )
                
                # Attach image
                product.image.save(f'{product.slug}.png', image_file, save=True)
                
                self.stdout.write(self.style.SUCCESS(f'  ✓ Created: {product_data["name"]} (₹{product_data["price"]})'))
        
        self.stdout.write(self.style.SUCCESS('\n✅ Database population complete!'))
        self.stdout.write(f'Total products created: {Product.objects.count()}')

    def generate_placeholder_image(self, product_name):
        """Generate a realistic placeholder image with PIL"""
        # Create image with product-specific colors
        colors = [
            ('#FF6B6B', '#FFE0E0'),  # Red
            ('#4ECDC4', '#E0F7F6'),  # Teal
            ('#45B7D1', '#E0F4FF'),  # Blue
            ('#FFA502', '#FFE8CC'),  # Orange
            ('#95E1D3', '#E8F9F6'),  # Mint
            ('#F38181', '#FFE5E5'),  # Pink
            ('#AA96DA', '#F0EBFF'),  # Purple
            ('#FCBAD3', '#FFE5F0'),  # Light Pink
            ('#A8D8EA', '#E8F5FC'),  # Light Blue
            ('#AA96DA', '#F0EBFF'),  # Lavender
        ]
        
        # Select color based on product name hash
        color_idx = sum(ord(c) for c in product_name) % len(colors)
        primary_color, bg_color = colors[color_idx]
        
        # Create image
        img = Image.new('RGB', (400, 400), bg_color)
        draw = ImageDraw.Draw(img)
        
        # Draw gradient-like effect with rectangles
        for i in range(0, 400, 20):
            alpha = int((i / 400) * 255)
            draw.rectangle([i, 0, i+20, 400], fill=primary_color)
        
        # Add product icon/pattern
        draw.ellipse([50, 50, 350, 350], fill=primary_color, outline=primary_color)
        draw.ellipse([100, 100, 300, 300], fill=bg_color, outline=bg_color)
        draw.ellipse([150, 150, 250, 250], fill=primary_color, outline=primary_color)
        
        # Add text (simplified, no font specified)
        text_lines = product_name.split()[:2]
        text = '\n'.join(text_lines)
        
        try:
            # Try to use default font
            draw.text((200, 200), text, fill='#333333', anchor='mm', align='center')
        except:
            pass  # If font fails, just skip text
        
        # Save to BytesIO
        img_io = BytesIO()
        img.save(img_io, format='PNG')
        img_io.seek(0)
        
        return ContentFile(img_io.getvalue(), name=f'{slugify(product_name)}.png')


if __name__ == '__main__':
    from django.core.management import execute_from_command_line
    import sys
    
    # Make this file runnable
    sys.argv = ['manage.py', 'seed_products']
    execute_from_command_line(sys.argv)
