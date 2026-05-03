(function () {
    const AUTH_COPY = {
        vi: {
            documentTitle: 'Đăng nhập / Đăng ký - PromptVeo',
            welcomeTitle: 'Welcome to PromptVeo',
            loginUsernameLabel: 'Tên đăng nhập hoặc Email',
            loginPasswordLabel: 'Mật khẩu',
            signupUsernameLabel: 'Tên đăng nhập',
            signupUsernameHelp: 'Ít nhất 3 ký tự',
            signupEmailLabel: 'Email',
            signupPasswordLabel: 'Mật khẩu',
            signupPasswordConfirmLabel: 'Xác nhận mật khẩu',
            loginButton: 'Đăng nhập',
            signupButton: 'Tạo tài khoản',
            loginSwitchLead: 'Chưa có tài khoản?',
            loginSwitchAction: 'Đăng ký ngay',
            signupSwitchLead: 'Đã có tài khoản?',
            signupSwitchAction: 'Đăng nhập',
            dividerText: 'hoặc',
            backHome: 'Quay lại trang chủ',
            usernameOrEmailPlaceholder: 'Nhập tên đăng nhập hoặc email',
            usernamePlaceholder: 'Chọn tên đăng nhập của bạn',
            emailPlaceholder: 'Nhập địa chỉ email',
            passwordPlaceholder: 'Nhập mật khẩu',
            confirmPasswordPlaceholder: 'Nhập lại mật khẩu',
            closeLabel: 'Đóng',
            fillAll: 'Vui lòng điền đầy đủ thông tin',
            loggingIn: 'Đang đăng nhập...',
            loginSuccess: 'Đăng nhập thành công! Đang chuyển hướng...',
            loginFailed: 'Đăng nhập thất bại',
            connectionError: 'Lỗi kết nối. Vui lòng kiểm tra kết nối mạng.',
            usernameMin: 'Tên đăng nhập phải có ít nhất 3 ký tự',
            passwordMin: 'Mật khẩu phải có ít nhất 6 ký tự',
            passwordMismatch: 'Mật khẩu không khớp',
            invalidEmail: 'Vui lòng nhập địa chỉ email hợp lệ',
            creatingAccount: 'Đang tạo tài khoản...',
            signupSuccess: 'Tạo tài khoản thành công! Đang đăng nhập...',
            signupFailed: 'Đăng ký thất bại',
            togglePassword: 'Hiện hoặc ẩn mật khẩu'
        },
        en: {
            documentTitle: 'Login / Sign up - PromptVeo',
            welcomeTitle: 'Welcome to PromptVeo',
            loginUsernameLabel: 'Username or Email',
            loginPasswordLabel: 'Password',
            signupUsernameLabel: 'Username',
            signupUsernameHelp: 'At least 3 characters',
            signupEmailLabel: 'Email',
            signupPasswordLabel: 'Password',
            signupPasswordConfirmLabel: 'Confirm password',
            loginButton: 'Login',
            signupButton: 'Create account',
            loginSwitchLead: "Don't have an account?",
            loginSwitchAction: 'Sign up now',
            signupSwitchLead: 'Already have an account?',
            signupSwitchAction: 'Login',
            dividerText: 'or',
            backHome: 'Back to home',
            usernameOrEmailPlaceholder: 'Enter username or email',
            usernamePlaceholder: 'Choose your username',
            emailPlaceholder: 'Enter your email address',
            passwordPlaceholder: 'Enter your password',
            confirmPasswordPlaceholder: 'Re-enter your password',
            closeLabel: 'Close',
            fillAll: 'Please fill in all required information',
            loggingIn: 'Signing in...',
            loginSuccess: 'Login successful! Redirecting...',
            loginFailed: 'Login failed',
            connectionError: 'Connection error. Please check your network.',
            usernameMin: 'Username must be at least 3 characters',
            passwordMin: 'Password must be at least 6 characters',
            passwordMismatch: 'Passwords do not match',
            invalidEmail: 'Please enter a valid email address',
            creatingAccount: 'Creating account...',
            signupSuccess: 'Account created successfully! Signing you in...',
            signupFailed: 'Sign up failed',
            togglePassword: 'Show or hide password'
        }
    };

    const API_BASE_URL = window.location.origin;
    const GUEST_LANGUAGE_KEY = 'promptveo_guest_language';
    const CURRENT_USER_LANGUAGE_KEY = 'promptveo_current_user_language_key';
    const USER_LANGUAGE_PREFIX = 'promptveo_language_';

    function getStoredLanguage() {
        const currentUserLanguageKey = localStorage.getItem(CURRENT_USER_LANGUAGE_KEY);
        if (currentUserLanguageKey) {
            return localStorage.getItem(currentUserLanguageKey) || localStorage.getItem(GUEST_LANGUAGE_KEY) || 'vi';
        }
        return localStorage.getItem(GUEST_LANGUAGE_KEY) || 'vi';
    }

    function getLanguage() {
        if (typeof window.getAppLanguage === 'function') {
            return window.getAppLanguage();
        }
        return getStoredLanguage();
    }

    function setLanguage(language) {
        const normalized = language === 'en' ? 'en' : 'vi';
        if (typeof window.setAppLanguage === 'function') {
            window.setAppLanguage(normalized);
        } else {
            localStorage.setItem(GUEST_LANGUAGE_KEY, normalized);
            window.dispatchEvent(new CustomEvent('languagechange', {
                detail: { language: normalized }
            }));
        }
    }

    function persistLanguageForUser(user, language) {
        const userIdentifier = user && (user.id || user.username || user.email);
        if (!userIdentifier) return;
        const storageKey = `${USER_LANGUAGE_PREFIX}${userIdentifier}`;
        localStorage.setItem(storageKey, language);
        localStorage.setItem(CURRENT_USER_LANGUAGE_KEY, storageKey);
    }

    document.addEventListener('DOMContentLoaded', function () {
        const authRoot = document.querySelector('[data-auth-ui-root]');
        if (!authRoot) return;

        const mode = authRoot.dataset.authMode || 'modal';
        const authModal = document.getElementById('authModal');
        const alertContainer = document.getElementById('authAlertContainer');
        const authTitle = document.getElementById('authPanelTitle');
        const authLanguageSelect = document.getElementById('authLanguageSelect');
        const loginForm = document.getElementById('loginForm');
        const signupForm = document.getElementById('signupForm');
        const loginBtn = document.getElementById('loginBtn');
        const signupBtn = document.getElementById('signupBtn');
        const loginUsername = document.getElementById('loginUsername');
        const loginPassword = document.getElementById('loginPassword');
        const signupUsername = document.getElementById('signupUsername');
        const signupEmail = document.getElementById('signupEmail');
        const signupPassword = document.getElementById('signupPassword');
        const signupPasswordConfirm = document.getElementById('signupPasswordConfirm');
        const panes = Array.from(document.querySelectorAll('[data-auth-pane]'));
        const switchButtons = Array.from(document.querySelectorAll('[data-auth-switch]'));
        const openButtons = Array.from(document.querySelectorAll('[data-auth-open]'));
        const closeButtons = Array.from(document.querySelectorAll('[data-auth-close]'));
        const passwordToggles = Array.from(document.querySelectorAll('[data-auth-toggle]'));

        let activeMode = 'login';
        let loadingState = { login: false, signup: false };

        function t(key) {
            const lang = getLanguage();
            return (AUTH_COPY[lang] && AUTH_COPY[lang][key]) || AUTH_COPY.vi[key] || key;
        }

        function showAlert(message, type = 'info') {
            if (!alertContainer) return;
            const alert = document.createElement('div');
            alert.className = `alert alert-${type} alert-dismissible fade show`;
            alert.innerHTML = `
                ${message}
                <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="${t('closeLabel')}"></button>
            `;
            alertContainer.innerHTML = '';
            alertContainer.appendChild(alert);
            setTimeout(() => {
                alert.remove();
            }, 5000);
        }

        function renderButtons() {
            loginBtn.innerHTML = loadingState.login
                ? `<span class="spinner-border spinner-border-sm me-2"></span>${t('loggingIn')}`
                : `<i class="bi bi-box-arrow-in-right"></i><span>${t('loginButton')}</span>`;

            signupBtn.innerHTML = loadingState.signup
                ? `<span class="spinner-border spinner-border-sm me-2"></span>${t('creatingAccount')}`
                : `<i class="bi bi-person-plus"></i><span>${t('signupButton')}</span>`;

            loginBtn.disabled = loadingState.login;
            signupBtn.disabled = loadingState.signup;
        }

        function renderCopy() {
            document.title = mode === 'page' ? t('documentTitle') : document.title;
            if (authTitle) authTitle.textContent = t('welcomeTitle');

            const loginUsernameLabel = document.getElementById('authLoginUsernameLabel');
            const loginPasswordLabel = document.getElementById('authLoginPasswordLabel');
            const signupUsernameLabel = document.getElementById('authSignupUsernameLabel');
            const signupUsernameHelp = document.getElementById('authSignupUsernameHelp');
            const signupEmailLabel = document.getElementById('authSignupEmailLabel');
            const signupPasswordLabel = document.getElementById('authSignupPasswordLabel');
            const signupPasswordConfirmLabel = document.getElementById('authSignupPasswordConfirmLabel');
            const loginSwitchLead = document.getElementById('authLoginSwitchLead');
            const loginSwitchAction = document.getElementById('authLoginSwitchAction');
            const signupSwitchLead = document.getElementById('authSignupSwitchLead');
            const signupSwitchAction = document.getElementById('authSignupSwitchAction');
            const dividerText = document.getElementById('authPageDividerText');
            const backHomeText = document.getElementById('authBackHomeText');

            if (loginUsernameLabel) loginUsernameLabel.textContent = t('loginUsernameLabel');
            if (loginPasswordLabel) loginPasswordLabel.textContent = t('loginPasswordLabel');
            if (signupUsernameLabel) signupUsernameLabel.textContent = t('signupUsernameLabel');
            if (signupUsernameHelp) signupUsernameHelp.textContent = t('signupUsernameHelp');
            if (signupEmailLabel) signupEmailLabel.textContent = t('signupEmailLabel');
            if (signupPasswordLabel) signupPasswordLabel.textContent = t('signupPasswordLabel');
            if (signupPasswordConfirmLabel) signupPasswordConfirmLabel.textContent = t('signupPasswordConfirmLabel');
            if (loginSwitchLead) loginSwitchLead.textContent = t('loginSwitchLead');
            if (loginSwitchAction) loginSwitchAction.textContent = t('loginSwitchAction');
            if (signupSwitchLead) signupSwitchLead.textContent = t('signupSwitchLead');
            if (signupSwitchAction) signupSwitchAction.textContent = t('signupSwitchAction');
            if (dividerText) dividerText.textContent = t('dividerText');
            if (backHomeText) backHomeText.textContent = t('backHome');

            if (loginUsername) loginUsername.placeholder = t('usernameOrEmailPlaceholder');
            if (loginPassword) loginPassword.placeholder = t('passwordPlaceholder');
            if (signupUsername) signupUsername.placeholder = t('usernamePlaceholder');
            if (signupEmail) signupEmail.placeholder = t('emailPlaceholder');
            if (signupPassword) signupPassword.placeholder = t('passwordPlaceholder');
            if (signupPasswordConfirm) signupPasswordConfirm.placeholder = t('confirmPasswordPlaceholder');

            if (authLanguageSelect) authLanguageSelect.value = getLanguage();

            closeButtons.forEach(button => {
                button.setAttribute('aria-label', t('closeLabel'));
            });
            passwordToggles.forEach(button => {
                button.setAttribute('aria-label', t('togglePassword'));
            });

            renderButtons();
        }

        function setActiveMode(nextMode) {
            activeMode = nextMode === 'signup' ? 'signup' : 'login';
            panes.forEach(pane => {
                const isActive = pane.dataset.authPane === activeMode;
                pane.classList.toggle('active', isActive);
                pane.hidden = !isActive;
            });
            renderCopy();
        }

        function focusActiveInput() {
            const target = activeMode === 'login' ? loginUsername : signupUsername;
            if (target) {
                window.setTimeout(() => target.focus(), 40);
            }
        }

        function openAuthModal(nextMode = 'login') {
            if (!authModal) return;
            setActiveMode(nextMode);
            authModal.classList.add('is-open');
            authModal.setAttribute('aria-hidden', 'false');
            document.body.classList.add('pv-auth-locked');
            focusActiveInput();
        }

        function closeAuthModal(clearPending = true) {
            if (!authModal) return;
            authModal.classList.remove('is-open');
            authModal.setAttribute('aria-hidden', 'true');
            document.body.classList.remove('pv-auth-locked');
            if (clearPending && typeof window.clearPendingProtectedAction === 'function') {
                window.clearPendingProtectedAction();
            }
        }

        function persistLanguageFromUserResponse(user) {
            persistLanguageForUser(user, getLanguage());
        }

        async function completeAuthSuccess() {
            if (typeof window.checkAuth === 'function') {
                await window.checkAuth();
            }

            if (mode === 'modal' && typeof window.consumePendingProtectedAction === 'function') {
                closeAuthModal(false);
                window.consumePendingProtectedAction();
                return;
            }

            window.location.href = '/dashboard';
        }

        async function loginUser(username, password) {
            const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            });

            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || data.message || t('loginFailed'));
            }

            localStorage.setItem('user_access_token', data.access_token);
            localStorage.setItem('refresh_token', data.refresh_token);
            persistLanguageFromUserResponse(data.user);
            return data;
        }

        async function handleLoginSubmit(event) {
            event.preventDefault();

            const username = loginUsername.value.trim();
            const password = loginPassword.value;
            if (!username || !password) {
                showAlert(t('fillAll'), 'warning');
                return;
            }

            loadingState.login = true;
            renderButtons();

            try {
                await loginUser(username, password);
                showAlert(t('loginSuccess'), 'success');
                window.setTimeout(async () => {
                    await completeAuthSuccess();
                }, 900);
            } catch (error) {
                showAlert(error.message || t('loginFailed'), 'danger');
                loadingState.login = false;
                renderButtons();
            }
        }

        async function handleSignupSubmit(event) {
            event.preventDefault();

            const username = signupUsername.value.trim();
            const email = signupEmail.value.trim();
            const password = signupPassword.value;
            const passwordConfirm = signupPasswordConfirm.value;

            if (!username || !email || !password || !passwordConfirm) {
                showAlert(t('fillAll'), 'warning');
                return;
            }
            if (username.length < 3) {
                showAlert(t('usernameMin'), 'warning');
                return;
            }
            if (password.length < 6) {
                showAlert(t('passwordMin'), 'warning');
                return;
            }
            if (password !== passwordConfirm) {
                showAlert(t('passwordMismatch'), 'warning');
                return;
            }
            const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
            if (!emailRegex.test(email)) {
                showAlert(t('invalidEmail'), 'warning');
                return;
            }

            loadingState.signup = true;
            renderButtons();

            try {
                const response = await fetch(`${API_BASE_URL}/api/auth/signup`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username, email, password })
                });

                const data = await response.json();
                if (!response.ok) {
                    throw new Error(data.error || data.message || t('signupFailed'));
                }

                showAlert(t('signupSuccess'), 'success');
                window.setTimeout(async () => {
                    try {
                        await loginUser(username, password);
                        await completeAuthSuccess();
                    } catch (error) {
                        showAlert(error.message || t('loginFailed'), 'danger');
                        loadingState.signup = false;
                        renderButtons();
                    }
                }, 800);
            } catch (error) {
                showAlert(error.message || t('signupFailed'), 'danger');
                loadingState.signup = false;
                renderButtons();
            }
        }

        function handlePasswordToggle(button) {
            const inputId = button.dataset.authToggle;
            const input = document.getElementById(inputId);
            if (!input) return;
            const icon = button.querySelector('i');
            const isPassword = input.type === 'password';
            input.type = isPassword ? 'text' : 'password';
            if (icon) {
                icon.classList.toggle('bi-eye', !isPassword);
                icon.classList.toggle('bi-eye-slash', isPassword);
            }
        }

        switchButtons.forEach(button => {
            button.addEventListener('click', () => setActiveMode(button.dataset.authSwitch));
        });
        openButtons.forEach(button => {
            button.addEventListener('click', event => {
                if (!authModal) return;
                event.preventDefault();
                openAuthModal(button.dataset.authOpen || 'login');
            });
        });
        closeButtons.forEach(button => {
            button.addEventListener('click', closeAuthModal);
        });
        passwordToggles.forEach(button => {
            button.addEventListener('click', () => handlePasswordToggle(button));
        });

        if (authModal) {
            authModal.addEventListener('click', event => {
                if (event.target === authModal) {
                    closeAuthModal();
                }
            });
            document.addEventListener('keydown', event => {
                if (event.key === 'Escape' && authModal.classList.contains('is-open')) {
                    closeAuthModal();
                }
            });
            window.openAuthModal = openAuthModal;
            window.closeAuthModal = closeAuthModal;
        }

        if (authLanguageSelect) {
            authLanguageSelect.addEventListener('change', event => {
                setLanguage(event.target.value);
                renderCopy();
            });
        }

        window.addEventListener('languagechange', renderCopy);
        loginForm.addEventListener('submit', handleLoginSubmit);
        signupForm.addEventListener('submit', handleSignupSubmit);

        renderCopy();
        setActiveMode(authRoot.dataset.initialMode || 'login');

        if (mode === 'page') {
            const accessToken = localStorage.getItem('user_access_token');
            if (accessToken) {
                fetch(`${API_BASE_URL}/api/auth/me`, {
                    headers: { 'Authorization': `Bearer ${accessToken}` }
                }).then(response => {
                    if (response.ok) {
                        window.location.href = '/dashboard';
                    }
                }).catch(() => null);
            }
        }
    });
})();
