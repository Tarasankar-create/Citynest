/**
 * CityNest Real-Time SSE & Desktop Web Push Notification Client
 *
 * Automatically connects to CityNest's /api/notifications/stream/ SSE stream,
 * updates navbar bell badges, requests browser desktop notification permission,
 * and spawns native desktop notifications even when the browser tab is minimized.
 */

(function (window) {
  'use strict';

  var CityNestNotifications = {
    eventSource: null,
    options: {
      streamUrl: '/api/notifications/stream/',
      badgeSelector: '#notification-badge',
      soundUrl: null,
      requestDesktopPermission: true,
      onNotification: null,
      onConnect: null,
    },

    init: function (customOptions) {
      if (customOptions) {
        for (var key in customOptions) {
          if (customOptions.hasOwnProperty(key)) {
            this.options[key] = customOptions[key];
          }
        }
      }

      // 1. Request desktop notification permission if supported
      if (this.options.requestDesktopPermission && 'Notification' in window) {
        if (Notification.permission === 'default') {
          Notification.requestPermission().then(function (permission) {
            console.log('[CityNest] Desktop notification permission:', permission);
          });
        }
      }

      // 2. Connect to Server-Sent Events (SSE) stream
      this.connect();
    },

    connect: function () {
      var self = this;
      if (self.eventSource) {
        self.eventSource.close();
      }

      var url = self.options.streamUrl;
      if (url.indexOf('user_id=') === -1 && url.indexOf('token=') === -1) {
        var token = null;
        var uid = null;
        try {
          token = window.AUTH_TOKEN || localStorage.getItem('token') || localStorage.getItem('access_token');
          uid = window.CURRENT_USER_ID || localStorage.getItem('user_id') || localStorage.getItem('userId');
        } catch (e) {}

        var sep = url.indexOf('?') === -1 ? '?' : '&';
        if (token) {
          url += sep + 'token=' + encodeURIComponent(token);
        } else if (uid) {
          url += sep + 'user_id=' + encodeURIComponent(uid);
        }
      }

      self.eventSource = new EventSource(url);

      self.eventSource.addEventListener('connected', function (event) {
        console.log('[CityNest] Connected to real-time notification stream.');
        if (typeof self.options.onConnect === 'function') {
          self.options.onConnect(event);
        }
      });

      self.eventSource.addEventListener('notification', function (event) {
        try {
          var notif = JSON.parse(event.data);
          self.handleNotification(notif);
        } catch (e) {
          console.error('[CityNest] Error parsing notification SSE payload:', e);
        }
      });

      self.eventSource.addEventListener('ping', function () {
        // Keep-alive heartbeat
      });

      self.eventSource.onerror = function () {
        // EventSource automatically reconnects on error
        console.warn('[CityNest] Notification stream lost. Reconnecting...');
      };
    },

    handleNotification: function (notif) {
      var self = this;

      // Increment / update navbar unread badge if selector provided
      if (self.options.badgeSelector) {
        var badge = document.querySelector(self.options.badgeSelector);
        if (badge) {
          var current = parseInt(badge.textContent, 10) || 0;
          badge.textContent = current + 1;
          badge.style.display = 'inline-block';
        }
      }

      // Optional sound chime
      if (self.options.soundUrl) {
        try {
          var audio = new Audio(self.options.soundUrl);
          audio.play().catch(function () {});
        } catch (e) {}
      }

      // Custom callback
      if (typeof self.options.onNotification === 'function') {
        self.options.onNotification(notif);
      }

      // Native Browser Desktop Notification
      if ('Notification' in window && Notification.permission === 'granted') {
        var pushOpts = notif.web_push_options || {};
        var title = pushOpts.title || notif.title || 'CityNest Alert';
        var options = {
          body: pushOpts.body || notif.message,
          icon: pushOpts.icon || '/static/images/citynest-logo.png',
          badge: pushOpts.badge || '/static/images/citynest-badge.png',
          tag: pushOpts.tag || ('notif-' + notif.id),
          data: pushOpts.data || { url: notif.action_url || '/dashboard' },
        };

        var desktopNotif = new Notification(title, options);
        desktopNotif.onclick = function (event) {
          event.preventDefault();
          window.focus();
          var targetUrl = (options.data && options.data.url) ? options.data.url : '/dashboard';
          if (targetUrl) {
            window.location.href = targetUrl;
          }
          desktopNotif.close();
        };
      }
    },

    disconnect: function () {
      if (this.eventSource) {
        this.eventSource.close();
        this.eventSource = null;
        console.log('[CityNest] Disconnected from notification stream.');
      }
    },
  };

  window.CityNestNotifications = CityNestNotifications;
})(window);
