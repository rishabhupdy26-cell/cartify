from django.core.management.base import BaseCommand
from gamification.models import Level, Badge, Mission, Reward


class Command(BaseCommand):
    help = 'Seed initial gamification data (levels, badges, missions, rewards)'

    def handle(self, *args, **options):
        self._seed_levels()
        self._seed_badges()
        self._seed_missions()
        self._seed_rewards()
        self.stdout.write(self.style.SUCCESS('Gamification data seeded!'))

    def _seed_levels(self):
        levels = [
            (1, 'Beginner', 0, 'fa-seedling', '#6c757d'),
            (2, 'Shopper', 200, 'fa-cart-shopping', '#007aff'),
            (3, 'Smart Shopper', 500, 'fa-brain', '#5856d6'),
            (4, 'Pro Shopper', 1000, 'fa-bolt', '#ff9500'),
            (5, 'VIP Shopper', 2500, 'fa-gem', '#ff2d55'),
            (6, 'Cartify Legend', 5000, 'fa-crown', '#ffd700'),
        ]
        benefits = {
            1: 'Access to Cartify Rewards',
            2: 'Early access to flash sales',
            3: 'Exclusive coupon drops\nPriority support',
            4: 'Double points weekends\nExclusive badges',
            5: 'VIP-only rewards\nFree shipping coupons',
            6: 'All benefits unlocked\nLegend badge\nMax rewards access',
        }
        for num, title, xp, icon, color in levels:
            Level.objects.update_or_create(
                level_number=num,
                defaults={
                    'title': title, 'xp_required': xp,
                    'icon': icon, 'color': color,
                    'benefits': benefits.get(num, ''),
                },
            )
        self.stdout.write(f'  Created {len(levels)} levels')

    def _seed_badges(self):
        badges = [
            ('First Purchase', 'Complete your first order', 'fa-bag-shopping',
             '🛍️', '#00c853', 'first_purchase', 1, 50, 1),
            ('Wishlist Master', 'Add 10 products to wishlist', 'fa-heart',
             '❤️', '#ff2d55', 'wishlist_count', 10, 30, 2),
            ('Review Expert', 'Write 5 product reviews', 'fa-star',
             '⭐', '#ff9500', 'review_count', 5, 50, 3),
            ('7-Day Streak', 'Maintain a 7-day login streak', 'fa-fire',
             '🔥', '#ff3b30', 'streak_days', 7, 100, 4),
            ('Big Spender', 'Spend ₹10,000 total', 'fa-gem',
             '💎', '#5856d6', 'total_spent', 10000, 200, 5),
            ('Mission Master', 'Complete 20 daily missions', 'fa-bullseye',
             '🎯', '#007aff', 'mission_count', 20, 150, 6),
            ('Cartify Legend', 'Reach the highest level', 'fa-crown',
             '🏆', '#ffd700', 'max_level', 1, 500, 7),
        ]
        for name, desc, icon, emoji, color, req_type, req_val, bonus, order in badges:
            Badge.objects.update_or_create(
                name=name,
                defaults={
                    'description': desc, 'icon': icon, 'emoji': emoji,
                    'color': color, 'requirement_type': req_type,
                    'requirement_value': req_val, 'bonus_points': bonus,
                    'sort_order': order,
                },
            )
        self.stdout.write(f'  Created {len(badges)} badges')

    def _seed_missions(self):
        missions = [
            ('Add 3 products to wishlist', 'wishlist_add', 3, 30, 'fa-heart', 1),
            ('View 5 products', 'product_view', 5, 20, 'fa-eye', 2),
            ('Complete a purchase', 'purchase', 1, 100, 'fa-shopping-cart', 3),
            ('Write a review', 'review', 1, 25, 'fa-pencil', 4),
        ]
        for title, mtype, target, xp, icon, order in missions:
            Mission.objects.update_or_create(
                title=title,
                defaults={
                    'mission_type': mtype, 'target_count': target,
                    'reward_xp': xp, 'icon': icon, 'sort_order': order,
                },
            )
        self.stdout.write(f'  Created {len(missions)} missions')

    def _seed_rewards(self):
        rewards = [
            ('₹50 OFF Coupon', 'flat_coupon', 50, 500,
             'fa-ticket', '🏷️', '#00c853', 1),
            ('₹100 OFF Coupon', 'flat_coupon', 100, 1000,
             'fa-ticket', '💰', '#007aff', 2),
            ('FREE SHIPPING', 'free_shipping', 0, 2000,
             'fa-truck-fast', '🚚', '#5856d6', 3),
            ('₹500 OFF Coupon', 'flat_coupon', 500, 5000,
             'fa-gift', '🎁', '#ff2d55', 4),
        ]
        for name, rtype, val, pts, icon, emoji, color, order in rewards:
            Reward.objects.update_or_create(
                name=name,
                defaults={
                    'reward_type': rtype, 'value': val,
                    'points_required': pts, 'icon': icon,
                    'emoji': emoji, 'color': color, 'sort_order': order,
                },
            )
        self.stdout.write(f'  Created {len(rewards)} rewards')
