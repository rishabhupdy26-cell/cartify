from django.contrib.auth import get_user_model
User = get_user_model()

username = 'admin'
email = 'admin@shop.com'
password = 'admin123'

user = User.objects.filter(username=username).first()
if user is None:
    user = User.objects.create_superuser(username, email, password)
    print("✅ Superuser 'admin' created successfully!")
else:
    user.email = email
    user.set_password(password)
    user.is_active = True
    user.is_staff = True
    user.is_superuser = True
    user.save()
    print("✅ Superuser 'admin' password updated successfully!")

duplicates = User.objects.filter(is_superuser=True).exclude(pk=user.pk)
duplicate_count = duplicates.count()
duplicates.delete()

print(f"Username: {username}")
print(f"Email: {email}")
print(f"Password: {password}")
print(f"Duplicate superuser accounts removed: {duplicate_count}")
