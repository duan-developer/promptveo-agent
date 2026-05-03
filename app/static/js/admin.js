/**
 * Admin panel shared utilities.
 */

class AdminAPI {
    constructor() {
        this.baseURL = '/admin/api';
    }

    getToken() {
        return localStorage.getItem('admin_access_token');
    }

    async request(endpoint, options = {}) {
        const token = this.getToken();

        if (!token) {
            window.location.href = '/admin/login';
            throw new Error('Chưa đăng nhập');
        }

        const headers = {
            Authorization: `Bearer ${token}`,
            'Content-Type': 'application/json',
            ...options.headers
        };

        const response = await fetch(`${this.baseURL}${endpoint}`, {
            ...options,
            headers
        });

        if (response.status === 401 || response.status === 403) {
            localStorage.removeItem('admin_access_token');
            window.location.href = '/admin/login';
            throw new Error('Phiên đăng nhập đã hết hạn');
        }

        return response;
    }

    async get(endpoint, params = {}) {
        const queryString = new URLSearchParams(params).toString();
        const url = queryString ? `${endpoint}?${queryString}` : endpoint;
        const response = await this.request(url);
        return response.json();
    }

    async post(endpoint, data = {}) {
        const response = await this.request(endpoint, {
            method: 'POST',
            body: JSON.stringify(data)
        });
        return response.json();
    }

    async delete(endpoint) {
        const response = await this.request(endpoint, {
            method: 'DELETE'
        });
        return response.json();
    }
}

class ToastManager {
    constructor() {
        this.container = document.getElementById('toastContainer');
        if (!this.container) {
            this.container = document.createElement('div');
            this.container.id = 'toastContainer';
            this.container.className = 'toast-container';
            document.body.appendChild(this.container);
        }
        this.ensureAnimationStyles();
    }

    ensureAnimationStyles() {
        if (document.getElementById('adminToastStyles')) {
            return;
        }

        const style = document.createElement('style');
        style.id = 'adminToastStyles';
        style.textContent = `
            @keyframes toast-progress {
                from { width: 100%; }
                to { width: 0%; }
            }
            @keyframes toast-slide-in {
                from { transform: translateY(-8px) scale(0.98); opacity: 0; }
                to { transform: translateY(0) scale(1); opacity: 1; }
            }
            @keyframes toast-slide-out {
                from { transform: translateY(0) scale(1); opacity: 1; }
                to { transform: translateY(-8px) scale(0.98); opacity: 0; }
            }
            .toast {
                animation: toast-slide-in 0.22s ease forwards;
                overflow: hidden;
                position: relative;
            }
            .toast.hiding {
                animation: toast-slide-out 0.2s ease forwards;
            }
        `;
        document.head.appendChild(style);
    }

    show(message, type = 'info', duration = 4000) {
        const tone = {
            success: { title: 'Thành công', color: '#16a34a', icon: 'bi-check-circle-fill' },
            error: { title: 'Lỗi', color: '#dc2626', icon: 'bi-x-octagon-fill' },
            warning: { title: 'Cảnh báo', color: '#d97706', icon: 'bi-exclamation-triangle-fill' },
            info: { title: 'Thông tin', color: '#2563eb', icon: 'bi-info-circle-fill' }
        }[type] || { title: 'Thông tin', color: '#2563eb', icon: 'bi-info-circle-fill' };

        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        toast.innerHTML = `
            <div style="display:flex;gap:12px;padding:16px 18px;">
                <div style="width:38px;height:38px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:${tone.color}15;color:${tone.color};flex:0 0 auto;">
                    <i class="bi ${tone.icon}"></i>
                </div>
                <div style="flex:1;min-width:0;">
                    <div style="font-size:0.9rem;font-weight:700;color:#101828;margin-bottom:4px;">${tone.title}</div>
                    <div style="font-size:0.84rem;line-height:1.5;color:#667085;">${message}</div>
                </div>
                <button type="button" style="border:0;background:transparent;color:#98a2b3;font-size:1rem;padding:0;line-height:1;cursor:pointer;" aria-label="Đóng thông báo">
                    <i class="bi bi-x-lg"></i>
                </button>
            </div>
            <div style="height:3px;background:${tone.color};animation:toast-progress ${duration}ms linear forwards;"></div>
        `;

        const closeButton = toast.querySelector('button');
        closeButton.addEventListener('click', () => this.hide(toast));

        this.container.appendChild(toast);

        setTimeout(() => this.hide(toast), duration);
        return toast;
    }

    hide(toast) {
        if (!toast || toast.classList.contains('hiding')) {
            return;
        }
        toast.classList.add('hiding');
        setTimeout(() => toast.remove(), 200);
    }

    success(message, duration = 4000) {
        return this.show(message, 'success', duration);
    }

    error(message, duration = 5000) {
        return this.show(message, 'error', duration);
    }

    warning(message, duration = 4500) {
        return this.show(message, 'warning', duration);
    }

    info(message, duration = 4000) {
        return this.show(message, 'info', duration);
    }
}

class ConfirmModal {
    constructor() {
        this.instance = null;
        this.init();
    }

    init() {
        if (!document.getElementById('confirmModal')) {
            document.body.insertAdjacentHTML('beforeend', `
                <div class="modal fade" id="confirmModal" tabindex="-1" aria-hidden="true">
                    <div class="modal-dialog modal-dialog-centered">
                        <div class="modal-content">
                            <div class="modal-header">
                                <h5 class="modal-title" id="confirmModalTitle">Xác nhận</h5>
                                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Đóng"></button>
                            </div>
                            <div class="modal-body" id="confirmModalBody"></div>
                            <div class="modal-footer">
                                <button type="button" class="btn btn-admin-secondary" data-bs-dismiss="modal">Hủy</button>
                                <button type="button" class="btn btn-primary" id="confirmModalConfirm">Xác nhận</button>
                            </div>
                        </div>
                    </div>
                </div>
            `);
        }

        this.instance = new bootstrap.Modal(document.getElementById('confirmModal'));
    }

    show({
        title = 'Xác nhận',
        message = 'Bạn có chắc chắn muốn tiếp tục?',
        confirmText = 'Xác nhận',
        confirmClass = 'btn-primary',
        onConfirm = () => {}
    }) {
        document.getElementById('confirmModalTitle').textContent = title;
        document.getElementById('confirmModalBody').innerHTML = message;

        const confirmButton = document.getElementById('confirmModalConfirm');
        const clonedButton = confirmButton.cloneNode(true);
        clonedButton.textContent = confirmText;
        clonedButton.className = `btn ${confirmClass}`;
        confirmButton.parentNode.replaceChild(clonedButton, confirmButton);

        clonedButton.addEventListener('click', () => {
            this.instance.hide();
            onConfirm();
        });

        this.instance.show();
    }
}

class LoadingState {
    static table(tbody, colspan, message = 'Đang tải dữ liệu...') {
        tbody.innerHTML = `
            <tr>
                <td colspan="${colspan}">
                    <div class="loading-state">
                        <div class="spinner"></div>
                        <div style="margin-top:12px;font-size:0.88rem;">${message}</div>
                    </div>
                </td>
            </tr>
        `;
    }
}

class EmptyState {
    static table(tbody, colspan, title = 'Không có dữ liệu', description = 'Không tìm thấy kết quả phù hợp', icon = 'bi-inbox') {
        tbody.innerHTML = `
            <tr>
                <td colspan="${colspan}">
                    <div class="empty-state">
                        <div class="empty-state-icon"><i class="bi ${icon}"></i></div>
                        <div class="empty-state-title">${title}</div>
                        <div class="empty-state-description">${description}</div>
                    </div>
                </td>
            </tr>
        `;
    }
}

class PaginationRenderer {
    static render(container, pagination, onPageChange) {
        if (!pagination || pagination.pages <= 1) {
            container.innerHTML = '';
            return;
        }

        let html = `
            <li class="page-item ${!pagination.has_prev ? 'disabled' : ''}">
                <a class="page-link" href="#" data-page="${pagination.prev_page || 1}">
                    <i class="bi bi-chevron-left"></i>
                </a>
            </li>
        `;

        const startPage = Math.max(1, pagination.page - 2);
        const endPage = Math.min(pagination.pages, pagination.page + 2);

        for (let page = startPage; page <= endPage; page += 1) {
            html += `
                <li class="page-item ${page === pagination.page ? 'active' : ''}">
                    <a class="page-link" href="#" data-page="${page}">${page}</a>
                </li>
            `;
        }

        html += `
            <li class="page-item ${!pagination.has_next ? 'disabled' : ''}">
                <a class="page-link" href="#" data-page="${pagination.next_page || pagination.pages}">
                    <i class="bi bi-chevron-right"></i>
                </a>
            </li>
        `;

        container.innerHTML = html;
        container.querySelectorAll('.page-link').forEach((link) => {
            link.addEventListener('click', (event) => {
                event.preventDefault();
                if (link.parentElement.classList.contains('disabled')) {
                    return;
                }
                onPageChange(Number(link.dataset.page));
            });
        });
    }

    static renderInfo(container, pagination, noun = 'mục') {
        if (!pagination || !pagination.total) {
            container.textContent = `0 ${noun}`;
            return;
        }

        const start = (pagination.page - 1) * pagination.per_page + 1;
        const end = Math.min(pagination.page * pagination.per_page, pagination.total);
        container.textContent = `Hiển thị ${start}-${end} trên ${pagination.total} ${noun}`;
    }
}

const api = new AdminAPI();
const toast = new ToastManager();
const confirmModal = new ConfirmModal();

window.api = api;
window.toast = toast;
window.confirmModal = confirmModal;
window.LoadingState = LoadingState;
window.EmptyState = EmptyState;
window.PaginationRenderer = PaginationRenderer;
