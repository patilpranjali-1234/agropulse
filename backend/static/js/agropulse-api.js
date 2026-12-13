/**
 * Shared AGROPULSE REST API utility.
 * Provides consistent fetch wrappers, JSON parsing, timeout/network error handling,
 * and UI feedback helpers without exposing secrets or fabricating fallback data.
 */
(function (global) {
  "use strict";

  const DEFAULT_TIMEOUT_MS = 12000;

  function validateApiUrl(url) {
    if (typeof url !== "string" || !url.startsWith("/api/")) {
      throw new Error("API requests must use application-relative paths starting with /api/.");
    }
  }

  /**
   * Extract a clear, user-facing error message from an HTTP Response or parsed payload.
   * @param {Response} response
   * @param {object|null} parsedBody
   * @returns {Promise<{message: string, status: number, code: string|null, payload: object|null}>}
   */
  async function handleAPIError(response, parsedBody) {
    let body = parsedBody !== undefined ? parsedBody : null;

    if (body === undefined || body === null) {
      try {
        const text = await response.text();
        if (text) {
          try {
            body = JSON.parse(text);
          } catch (_jsonErr) {
            body = { error: text };
          }
        }
      } catch (_readErr) {
        body = null;
      }
    }

    const message =
      (body && typeof body === "object" && (body.error || body.message)) ||
      `Request failed with HTTP ${response.status}${response.statusText ? " " + response.statusText : ""}`;

    const code =
      body && typeof body === "object" && typeof body.code === "string"
        ? body.code
        : null;

    return {
      message,
      status: response.status,
      code,
      payload: body,
    };
  }

  async function requestJSON(method, url, data, options) {
    validateApiUrl(url);

    const opts = options || {};
    const timeoutMs = typeof opts.timeoutMs === "number" ? opts.timeoutMs : DEFAULT_TIMEOUT_MS;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timerId = controller
      ? setTimeout(function () {
          controller.abort();
        }, timeoutMs)
      : null;

    const fetchOptions = {
      method,
      headers: {
        Accept: "application/json",
      },
      credentials: "same-origin",
    };

    if (controller) {
      fetchOptions.signal = controller.signal;
    }

    if (data !== undefined) {
      fetchOptions.headers["Content-Type"] = "application/json";
      fetchOptions.body = JSON.stringify(data);
    }

    let response;
    try {
      response = await fetch(url, fetchOptions);
    } catch (networkErr) {
      if (timerId) clearTimeout(timerId);
      const isTimeout = networkErr && networkErr.name === "AbortError";
      const err = new Error(
        isTimeout
          ? "Request timed out while waiting for the AGROPULSE backend."
          : "Network error: unable to reach the AGROPULSE backend."
      );
      err.isNetworkError = !isTimeout;
      err.isTimeout = isTimeout;
      err.status = 0;
      throw err;
    }

    if (timerId) clearTimeout(timerId);

    const rawText = await response.text();
    let parsed = null;

    if (rawText) {
      try {
        parsed = JSON.parse(rawText);
      } catch (_parseErr) {
        if (!response.ok) {
          const httpErrInfo = await handleAPIError(response, { error: rawText });
          const err = new Error(httpErrInfo.message);
          err.status = httpErrInfo.status;
          err.code = httpErrInfo.code;
          err.payload = httpErrInfo.payload;
          throw err;
        }
        const malformedErr = new Error("Malformed JSON response received from the server.");
        malformedErr.status = response.status;
        malformedErr.isMalformedJSON = true;
        throw malformedErr;
      }
    }

    if (!response.ok || (parsed && parsed.success === false)) {
      const errInfo = await handleAPIError(response, parsed);
      const err = new Error(errInfo.message);
      err.status = errInfo.status;
      err.code = errInfo.code;
      err.payload = errInfo.payload;
      throw err;
    }

    return parsed !== null ? parsed : { success: true };
  }

  function getJSON(url, options) {
    return requestJSON("GET", url, undefined, options);
  }

  function postJSON(url, data, options) {
    return requestJSON("POST", url, data, options);
  }

  function putJSON(url, data, options) {
    return requestJSON("PUT", url, data, options);
  }

  function deleteJSON(url, options) {
    return requestJSON("DELETE", url, undefined, options);
  }

  function escapeHTML(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function setButtonLoading(buttonEl, isLoading, loadingLabel, idleLabel) {
    if (!buttonEl) return;
    if (isLoading) {
      if (!buttonEl.dataset.originalHtml) {
        buttonEl.dataset.originalHtml = buttonEl.innerHTML;
      }
      buttonEl.disabled = true;
      buttonEl.setAttribute("aria-busy", "true");
      buttonEl.classList.add("opacity-70", "cursor-not-allowed");
      if (loadingLabel) {
        const textSpan = buttonEl.querySelector("[data-btn-label]");
        if (textSpan) {
          textSpan.textContent = loadingLabel;
        }
      }
    } else {
      buttonEl.disabled = false;
      buttonEl.removeAttribute("aria-busy");
      buttonEl.classList.remove("opacity-70", "cursor-not-allowed");
      if (idleLabel) {
        const textSpan = buttonEl.querySelector("[data-btn-label]");
        if (textSpan) {
          textSpan.textContent = idleLabel;
        }
      } else if (buttonEl.dataset.originalHtml && !loadingLabel) {
        buttonEl.innerHTML = buttonEl.dataset.originalHtml;
      }
    }
  }

  global.AgroPulseAPI = {
    getJSON,
    postJSON,
    putJSON,
    deleteJSON,
    handleAPIError,
    escapeHTML,
    setButtonLoading,
  };
})(window);
