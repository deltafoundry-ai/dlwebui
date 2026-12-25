"use strict";

(function () {
  var body = document.body;
  var view = body.getAttribute("data-view");
  var rowsUrl = body.getAttribute("data-rows-url");
  var interval = parseFloat(body.getAttribute("data-refresh-interval"));
  if (!(interval > 0)) {
    interval = 0;
  }
  var rows = document.getElementById("rows");
  var backLink = document.getElementById("back");
  var feedLink = document.getElementById("feed");
  var notice = document.getElementById("notice");

  var TIMEOUT_MS = 10000;
  var STORAGE_KEY = "dlwebui.lastOpened";

  var lastText = null; // the last text this script itself placed in #rows
  var inFlight = false;
  var timer = null;

  function isVisible() {
    return document.visibilityState === "visible";
  }

  function clearTimer() {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function schedule() {
    clearTimer();
    if (interval > 0 && isVisible()) {
      timer = setTimeout(refresh, interval * 1000);
    }
  }

  function showNotice(text) {
    notice.textContent = text;
    notice.hidden = false;
  }

  function hideNotice() {
    notice.hidden = true;
  }

  // ---- selection on the builds view --------------------------------------

  function links() {
    return Array.prototype.slice.call(rows.querySelectorAll("a"));
  }

  function findLink(href) {
    var all = links();
    for (var i = 0; i < all.length; i++) {
      if (all[i].getAttribute("href") === href) {
        return all[i];
      }
    }
    return null;
  }

  function focusedLink() {
    var active = document.activeElement;
    if (active && active.tagName === "A" && rows.contains(active)) {
      return active;
    }
    return null;
  }

  function loadOpened() {
    try {
      return window.sessionStorage.getItem(STORAGE_KEY);
    } catch (err) {
      return null;
    }
  }

  function storeOpened(href) {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, href);
    } catch (err) {
      /* storage may be unavailable; the selection then starts at the top */
    }
  }

  function focusInitial() {
    var saved = loadOpened();
    var target = saved === null ? null : findLink(saved);
    if (target === null) {
      var all = links();
      target = all.length > 0 ? all[0] : null;
    }
    if (target !== null) {
      target.focus();
    }
  }

  function moveFocus(step) {
    var all = links();
    if (all.length === 0) {
      return;
    }
    var current = focusedLink();
    var index = current === null ? -1 : all.indexOf(current);
    var next;
    if (index === -1) {
      next = 0;
    } else {
      next = Math.min(Math.max(index + step, 0), all.length - 1);
    }
    all[next].focus();
  }

  // ---- scrolling ---------------------------------------------------------

  function documentHeight() {
    return Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);
  }

  function atBottom() {
    return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  }

  function scrollToBottom() {
    window.scrollTo(0, documentHeight());
  }

  // ---- refresh -----------------------------------------------------------

  function feedQuery() {
    var seen = rows.getAttribute("data-seen");
    var failing = rows.getAttribute("data-failing");
    var joiner = rowsUrl.indexOf("?") === -1 ? "?" : "&";
    return rowsUrl + joiner + "seen=" + encodeURIComponent(seen) +
      "&failing=" + encodeURIComponent(failing);
  }

  function place(text) {
    if (text === lastText) {
      return;
    }
    var had = focusedLink();
    var hadHref = had === null ? null : had.getAttribute("href");
    rows.innerHTML = text;
    lastText = text;
    if (view === "builds" && hadHref !== null) {
      var again = findLink(hadHref);
      if (again !== null) {
        again.focus({ preventScroll: true });
      }
    }
  }

  function append(text, response) {
    var follow = atBottom();
    rows.insertAdjacentHTML("beforeend", text);
    var seen = response.headers.get("Dlwebui-Seen");
    var failing = response.headers.get("Dlwebui-Failing");
    if (seen !== null) {
      rows.setAttribute("data-seen", seen);
    }
    if (failing !== null) {
      rows.setAttribute("data-failing", failing);
    }
    if (follow) {
      scrollToBottom();
    }
  }

  function refresh() {
    if (inFlight || !isVisible()) {
      return;
    }
    clearTimer();
    inFlight = true;

    var controller = new AbortController();
    var cutoff = setTimeout(function () {
      controller.abort();
    }, TIMEOUT_MS);
    var url = view === "feed" ? feedQuery() : rowsUrl;

    fetch(url, { cache: "no-store", signal: controller.signal })
      .then(function (response) {
        if (response.status !== 200) {
          showNotice("Refresh failed: HTTP " + response.status);
          return null;
        }
        return response.text().then(function (text) {
          if (view === "feed") {
            append(text, response);
          } else {
            place(text);
          }
          hideNotice();
        });
      })
      .catch(function () {
        showNotice("Refresh failed: no answer from the server");
      })
      .then(function () {
        clearTimeout(cutoff);
        inFlight = false;
        schedule();
      });
  }

  // ---- events ------------------------------------------------------------

  function follow(link) {
    if (link !== null) {
      window.location.assign(link.href);
    }
  }

  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.altKey || event.metaKey) {
      return;
    }
    switch (event.key) {
      case "r":
      case "R":
        event.preventDefault();
        refresh();
        break;
      case "f":
      case "F":
        if (feedLink !== null) {
          event.preventDefault();
          follow(feedLink);
        }
        break;
      case "Escape":
        event.preventDefault();
        follow(backLink);
        break;
      case "ArrowDown":
        if (view === "builds") {
          event.preventDefault();
          moveFocus(1);
        }
        break;
      case "ArrowUp":
        if (view === "builds") {
          event.preventDefault();
          moveFocus(-1);
        }
        break;
      default:
        break;
    }
  });

  document.addEventListener("visibilitychange", function () {
    if (!isVisible()) {
      clearTimer();
    } else if (interval > 0) {
      refresh();
    }
  });

  if (view === "builds") {
    rows.addEventListener("click", function (event) {
      var node = event.target;
      while (node !== null && node !== rows && node.tagName !== "A") {
        node = node.parentNode;
      }
      if (node !== null && node !== rows) {
        storeOpened(node.getAttribute("href"));
      }
    });
    focusInitial();
  }

  if (view === "feed") {
    if ("scrollRestoration" in window.history) {
      window.history.scrollRestoration = "manual";
    }
    scrollToBottom();
  }

  schedule();
})();
