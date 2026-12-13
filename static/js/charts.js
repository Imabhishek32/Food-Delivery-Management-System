// Renders Chart.js charts from <script type="application/json"> blocks (see json_script in templates).
document.addEventListener('DOMContentLoaded', function () {
  if (!window.Chart) { return; }
  function data(id) {
    var el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }
  var sales = data('sales-chart-data');
  var salesCanvas = document.getElementById('salesChart');
  if (sales && salesCanvas) {
    new Chart(salesCanvas, {
      data: {
        labels: sales.labels,
        datasets: [
          { type: 'bar', label: 'Revenue (Rs.)', data: sales.revenue, backgroundColor: '#8b5cf6', borderRadius: 6, yAxisID: 'y' },
          { type: 'line', label: 'Orders', data: sales.orders, borderColor: '#f59e0b', backgroundColor: '#f59e0b', tension: .3, yAxisID: 'y1' }
        ]
      },
      options: {
        responsive: true, interaction: { mode: 'index', intersect: false },
        scales: {
          y: { beginAtZero: true, title: { display: true, text: 'Revenue' } },
          y1: { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { precision: 0 }, title: { display: true, text: 'Orders' } }
        }
      }
    });
  }
  var status = data('status-chart-data');
  var statusCanvas = document.getElementById('statusChart');
  if (status && statusCanvas) {
    new Chart(statusCanvas, {
      type: 'doughnut',
      data: { labels: status.labels, datasets: [{ data: status.data,
        backgroundColor: ['#f59e0b', '#38bdf8', '#8b5cf6', '#6366f1', '#06b6d4', '#10b981', '#ef4444'] }] },
      options: { responsive: true, plugins: { legend: { position: 'bottom' } } }
    });
  }
});
