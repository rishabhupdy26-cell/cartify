/**
 * Gamification JS — Cartify
 * Handles mission claims, reward redemptions, and notifications.
 */
document.addEventListener('DOMContentLoaded', function () {
  const csrfToken = document.querySelector('[name=csrfmiddlewaretoken]')?.value
    || document.cookie.split(';').reduce((val, c) => {
      const [k, v] = c.trim().split('=');
      return k === 'csrftoken' ? v : val;
    }, '');

  function getCSRF() {
    const el = document.querySelector('[name=csrfmiddlewaretoken]');
    if (el) return el.value;
    const match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? match[1] : '';
  }

  function showToast(msg, icon, color) {
    const t = document.createElement('div');
    t.className = 'gam-toast';
    t.innerHTML = `<i class="fa-solid ${icon}" style="color:${color}"></i> ${msg}`;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 4200);
  }

  // Mission Claim
  document.querySelectorAll('.gam-claim-btn').forEach(btn => {
    btn.addEventListener('click', function () {
      const progressId = this.dataset.progressId;
      const card = this.closest('.gam-mission-card');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';

      fetch('/gamification/api/claim-mission/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          'X-CSRFToken': getCSRF(),
        },
        body: `progress_id=${progressId}`,
      })
        .then(r => r.json())
        .then(data => {
          if (data.success) {
            card.classList.add('claimed');
            btn.outerHTML = '<span class="gam-badge-earned"><i class="fa-solid fa-check"></i> Claimed</span>';
            showToast(`🎉 +${data.points} XP earned!`, 'fa-bolt', '#5856d6');

            if (data.level_up) {
              const modal = document.getElementById('gamLevelUpModal');
              const nameEl = document.getElementById('gamLevelUpName');
              if (modal && nameEl) {
                nameEl.textContent = `Level ${data.level_up.level} — ${data.level_up.title}`;
                modal.style.display = 'flex';
              }
            }
          } else {
            showToast(data.error || 'Could not claim', 'fa-exclamation-circle', '#ff3b30');
            btn.disabled = false;
            btn.innerHTML = 'Claim';
          }
        })
        .catch(() => {
          showToast('Network error', 'fa-wifi', '#ff3b30');
          btn.disabled = false;
          btn.innerHTML = 'Claim';
        });
    });
  });

  // Reward Redeem
  document.querySelectorAll('.gam-redeem-btn').forEach(btn => {
    btn.addEventListener('click', function () {
      const rewardId = this.dataset.rewardId;
      if (!confirm('Are you sure you want to redeem this reward?')) return;
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i>Redeeming...';

      fetch('/gamification/api/redeem-reward/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          'X-CSRFToken': getCSRF(),
        },
        body: `reward_id=${rewardId}`,
      })
        .then(r => r.json())
        .then(data => {
          if (data.success) {
            const modal = document.getElementById('gamRedeemModal');
            const textEl = document.getElementById('gamRedeemText');
            const codeEl = document.getElementById('gamRedeemCode');
            if (modal && textEl && codeEl) {
              textEl.textContent = `${data.reward_name} — ${data.points_spent} points spent`;
              codeEl.textContent = data.coupon_code;
              modal.style.display = 'flex';
            }
            showToast('🎁 Reward redeemed!', 'fa-gift', '#00c853');
          } else {
            showToast(data.error || 'Could not redeem', 'fa-exclamation-circle', '#ff3b30');
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-gift me-1"></i>Redeem Now';
          }
        })
        .catch(() => {
          showToast('Network error', 'fa-wifi', '#ff3b30');
          btn.disabled = false;
          btn.innerHTML = '<i class="fa-solid fa-gift me-1"></i>Redeem Now';
        });
    });
  });
});
