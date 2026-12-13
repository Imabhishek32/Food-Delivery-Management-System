// Razorpay checkout. Only the PUBLIC key id is present in the page; the secret never leaves the server.
(function () {
  var holder = document.getElementById('payment-data');
  var button = document.getElementById('pay-button');
  if (!holder || !button) { return; }
  var d = holder.dataset;
  var csrf = document.querySelector('meta[name="csrf-token"]').content;

  function post(url, payload) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      credentials: 'same-origin',
      body: JSON.stringify(payload)
    }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); });
  }

  function startPayment() {
    if (!window.Razorpay) { alert('Could not load the payment widget. Check your internet connection.'); return; }
    var rzp = new Razorpay({
      key: d.key, amount: d.amount, currency: 'INR', order_id: d.orderId,
      name: 'FoodMeal', description: d.description,
      prefill: { name: d.prefillName, email: d.prefillEmail, contact: d.prefillContact },
      theme: { color: '#7c3aed' },
      handler: function (response) {
        button.disabled = true; button.textContent = 'Verifying payment...';
        post(d.verifyUrl, {
          razorpay_order_id: response.razorpay_order_id,
          razorpay_payment_id: response.razorpay_payment_id,
          razorpay_signature: response.razorpay_signature
        }).then(function (res) {
          window.location.href = (res.body && res.body.redirect) ? res.body.redirect : d.failureUrl;
        }).catch(function () { window.location.href = d.failureUrl; });
      }
    });
    rzp.on('payment.failed', function (response) {
      var reason = (response.error && response.error.description) || 'Payment failed';
      post(d.failedUrl, { razorpay_order_id: d.orderId, reason: reason })
        .then(function () { window.location.href = d.failureUrl; })
        .catch(function () { window.location.href = d.failureUrl; });
    });
    rzp.open();
  }
  button.addEventListener('click', startPayment);
})();
