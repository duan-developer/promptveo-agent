(function() {
    'use strict';

    class NumberCounter {
        constructor() {
            this.counters = document.querySelectorAll('[data-count]');
            this.init();
        }

        init() {
            this.showAllFinal();
        }

        showAllFinal() {
            this.counters.forEach(el => {
                el.textContent = el.dataset.count;
            });
        }
    }

    class VideoSlider {
        constructor(container) {
            this.container = container;
            if (!this.container) return;

            this.track = container.querySelector('#sliderTrack');
            this.slides = container.querySelectorAll('.pv-slide');
            this.prevBtn = container.querySelector('#sliderPrev');
            this.nextBtn = container.querySelector('#sliderNext');
            this.dots = container.querySelectorAll('.pv-slider-dot');
            this.progressBar = container.querySelector('#sliderProgress');

            this.currentIndex = 0;
            this.totalSlides = this.slides.length;
            this.autoplayInterval = null;
            this.autoplayDelay = 10000;
            this.isPlaying = false;

            this.init();
        }

        init() {
            if (!this.track || this.totalSlides === 0) return;

            this.bindEvents();
            this.updateSlider();
            this.startAutoplay();
        }

        bindEvents() {
            // Navigation buttons
            if (this.prevBtn) {
                this.prevBtn.addEventListener('click', () => this.prev());
            }
            if (this.nextBtn) {
                this.nextBtn.addEventListener('click', () => this.next());
            }

            // Pagination dots
            this.dots.forEach((dot, index) => {
                dot.addEventListener('click', () => this.goTo(index));
            });

            // Pause autoplay on hover
            this.container.addEventListener('mouseenter', () => this.pauseAutoplay());
            this.container.addEventListener('mouseleave', () => this.startAutoplay());

            // Touch/swipe support
            this.setupTouchEvents();

            // Keyboard navigation
            this.container.addEventListener('keydown', (e) => this.handleKeyboard(e));
        }

        setupTouchEvents() {
            let startX = 0;
            let endX = 0;

            this.track.addEventListener('touchstart', (e) => {
                startX = e.touches[0].clientX;
                this.pauseAutoplay();
            }, { passive: true });

            this.track.addEventListener('touchend', (e) => {
                endX = e.changedTouches[0].clientX;
                const diff = startX - endX;

                if (Math.abs(diff) > 50) {
                    if (diff > 0) {
                        this.next();
                    } else {
                        this.prev();
                    }
                }
                this.startAutoplay();
            }, { passive: true });
        }

        handleKeyboard(e) {
            if (e.key === 'ArrowLeft') {
                this.prev();
            } else if (e.key === 'ArrowRight') {
                this.next();
            }
        }

        prev() {
            this.currentIndex = (this.currentIndex - 1 + this.totalSlides) % this.totalSlides;
            this.updateSlider();
            this.restartAutoplay();
        }

        next() {
            this.currentIndex = (this.currentIndex + 1) % this.totalSlides;
            this.updateSlider();
            this.restartAutoplay();
        }

        goTo(index) {
            if (index >= 0 && index < this.totalSlides) {
                this.currentIndex = index;
                this.updateSlider();
                this.restartAutoplay();
            }
        }

        updateSlider() {
            // Update track position
            this.track.style.transform = `translateX(-${this.currentIndex * 100}%)`;

            // Update slides
            this.slides.forEach((slide, index) => {
                const video = slide.querySelector('video');
                const isActive = index === this.currentIndex;

                slide.classList.toggle('active', isActive);

                if (video) {
                    if (isActive) {
                        // Lazy-load video source only when slide becomes active
                        if (!video.src && video.dataset.src) {
                            video.src = video.dataset.src;
                        }
                        // Auto-play active video
                        video.play().catch(() => {});
                        slide.classList.add('playing');
                    } else {
                        // Pause inactive videos
                        video.pause();
                        slide.classList.remove('playing');
                    }
                }
            });

            // Update dots
            this.dots.forEach((dot, index) => {
                dot.classList.toggle('active', index === this.currentIndex);
            });

            // Update progress bar
            if (this.progressBar) {
                const progress = ((this.currentIndex + 1) / this.totalSlides) * 100;
                this.progressBar.style.width = `${progress}%`;
            }
        }

        startAutoplay() {
            if (this.autoplayInterval) return;
            
            this.autoplayInterval = setInterval(() => {
                this.next();
            }, this.autoplayDelay);
        }

        pauseAutoplay() {
            if (this.autoplayInterval) {
                clearInterval(this.autoplayInterval);
                this.autoplayInterval = null;
            }
        }

        restartAutoplay() {
            this.pauseAutoplay();
            this.startAutoplay();
        }
    }

    function setupSmoothScroll() {
        document.querySelectorAll('a[href^="#"]').forEach(link => {
            link.addEventListener('click', (e) => {
                const href = link.getAttribute('href');
                const target = document.querySelector(href);

                if (target) {
                    e.preventDefault();
                    target.scrollIntoView({
                        behavior: 'smooth',
                        block: 'start'
                    });
                }
            });
        });
    }

    function init() {
        new NumberCounter();
        new VideoSlider(document.getElementById('videoSlider'));
        setupSmoothScroll();
        document.body.classList.add('loaded');
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    window.PromptVeoHomepage = {
        reinitialize: init
    };

})();
