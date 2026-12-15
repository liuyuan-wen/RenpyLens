function kx(a, o) {
  for (var i = 0; i < o.length; i++) {
    const c = o[i];
    if (typeof c != "string" && !Array.isArray(c)) {
      for (const s in c)
        if (s !== "default" && !(s in a)) {
          const d = Object.getOwnPropertyDescriptor(c, s);
          d && Object.defineProperty(a, s, d.get ? d : {
            enumerable: !0,
            get: () => c[s]
          });
        }
    }
  }
  return Object.freeze(Object.defineProperty(a, Symbol.toStringTag, { value: "Module" }));
}
function ub(a) {
  return a && a.__esModule && Object.prototype.hasOwnProperty.call(a, "default") ? a.default : a;
}
var nd = { exports: {} }, Ee = {};
var ay;
function Px() {
  if (ay) return Ee;
  ay = 1;
  var a = /* @__PURE__ */ Symbol.for("react.transitional.element"), o = /* @__PURE__ */ Symbol.for("react.portal"), i = /* @__PURE__ */ Symbol.for("react.fragment"), c = /* @__PURE__ */ Symbol.for("react.strict_mode"), s = /* @__PURE__ */ Symbol.for("react.profiler"), d = /* @__PURE__ */ Symbol.for("react.consumer"), m = /* @__PURE__ */ Symbol.for("react.context"), v = /* @__PURE__ */ Symbol.for("react.forward_ref"), y = /* @__PURE__ */ Symbol.for("react.suspense"), g = /* @__PURE__ */ Symbol.for("react.memo"), b = /* @__PURE__ */ Symbol.for("react.lazy"), h = /* @__PURE__ */ Symbol.for("react.activity"), E = /* @__PURE__ */ Symbol.for("react.view_transition"), x = Symbol.iterator;
  function T(M) {
    return M === null || typeof M != "object" ? null : (M = x && M[x] || M["@@iterator"], typeof M == "function" ? M : null);
  }
  var w = {
    isMounted: function() {
      return !1;
    },
    enqueueForceUpdate: function() {
    },
    enqueueReplaceState: function() {
    },
    enqueueSetState: function() {
    }
  }, C = Object.assign, _ = {};
  function A(M, X, te) {
    this.props = M, this.context = X, this.refs = _, this.updater = te || w;
  }
  A.prototype.isReactComponent = {}, A.prototype.setState = function(M, X) {
    if (typeof M != "object" && typeof M != "function" && M != null)
      throw Error(
        "takes an object of state variables to update or a function which returns an object of state variables."
      );
    this.updater.enqueueSetState(this, M, X, "setState");
  }, A.prototype.forceUpdate = function(M) {
    this.updater.enqueueForceUpdate(this, M, "forceUpdate");
  };
  function R() {
  }
  R.prototype = A.prototype;
  function N(M, X, te) {
    this.props = M, this.context = X, this.refs = _, this.updater = te || w;
  }
  var q = N.prototype = new R();
  q.constructor = N, C(q, A.prototype), q.isPureReactComponent = !0;
  var P = Array.isArray;
  function B() {
  }
  var z = { H: null, A: null, T: null, S: null }, Z = Object.prototype.hasOwnProperty;
  function le(M, X, te) {
    var ne = te.ref;
    return {
      $$typeof: a,
      type: M,
      key: X,
      ref: ne !== void 0 ? ne : null,
      props: te
    };
  }
  function J(M, X) {
    return le(M.type, X, M.props);
  }
  function W(M) {
    return typeof M == "object" && M !== null && M.$$typeof === a;
  }
  function oe(M) {
    var X = { "=": "=0", ":": "=2" };
    return "$" + M.replace(/[=:]/g, function(te) {
      return X[te];
    });
  }
  var re = /\/+/g;
  function ae(M, X) {
    return typeof M == "object" && M !== null && M.key != null ? oe("" + M.key) : X.toString(36);
  }
  function L(M) {
    switch (M.status) {
      case "fulfilled":
        return M.value;
      case "rejected":
        throw M.reason;
      default:
        switch (typeof M.status == "string" ? M.then(B, B) : (M.status = "pending", M.then(
          function(X) {
            M.status === "pending" && (M.status = "fulfilled", M.value = X);
          },
          function(X) {
            M.status === "pending" && (M.status = "rejected", M.reason = X);
          }
        )), M.status) {
          case "fulfilled":
            return M.value;
          case "rejected":
            throw M.reason;
        }
    }
    throw M;
  }
  function ee(M, X, te, ne, be) {
    var ve = typeof M;
    (ve === "undefined" || ve === "boolean") && (M = null);
    var ce = !1;
    if (M === null) ce = !0;
    else
      switch (ve) {
        case "bigint":
        case "string":
        case "number":
          ce = !0;
          break;
        case "object":
          switch (M.$$typeof) {
            case a:
            case o:
              ce = !0;
              break;
            case b:
              return ce = M._init, ee(
                ce(M._payload),
                X,
                te,
                ne,
                be
              );
          }
      }
    if (ce)
      return be = be(M), ce = ne === "" ? "." + ae(M, 0) : ne, P(be) ? (te = "", ce != null && (te = ce.replace(re, "$&/") + "/"), ee(be, X, te, "", function(ye) {
        return ye;
      })) : be != null && (W(be) && (be = J(
        be,
        te + (be.key == null || M && M.key === be.key ? "" : ("" + be.key).replace(
          re,
          "$&/"
        ) + "/") + ce
      )), X.push(be)), 1;
    ce = 0;
    var ie = ne === "" ? "." : ne + ":";
    if (P(M))
      for (var se = 0; se < M.length; se++)
        ne = M[se], ve = ie + ae(ne, se), ce += ee(
          ne,
          X,
          te,
          ve,
          be
        );
    else if (se = T(M), typeof se == "function")
      for (M = se.call(M), se = 0; !(ne = M.next()).done; )
        ne = ne.value, ve = ie + ae(ne, se++), ce += ee(
          ne,
          X,
          te,
          ve,
          be
        );
    else if (ve === "object") {
      if (typeof M.then == "function")
        return ee(
          L(M),
          X,
          te,
          ne,
          be
        );
      throw X = String(M), Error(
        "Objects are not valid as a React child (found: " + (X === "[object Object]" ? "object with keys {" + Object.keys(M).join(", ") + "}" : X) + "). If you meant to render a collection of children, use an array instead."
      );
    }
    return ce;
  }
  function F(M, X, te) {
    if (M == null) return M;
    var ne = [], be = 0;
    return ee(M, ne, "", "", function(ve) {
      return X.call(te, ve, be++);
    }), ne;
  }
  function $(M) {
    if (M._status === -1) {
      var X = M._result, te = X();
      te.then(
        function(ne) {
          (M._status === 0 || M._status === -1) && (M._status = 1, M._result = ne, te.status === void 0 && (te.status = "fulfilled", te.value = ne));
        },
        function(ne) {
          (M._status === 0 || M._status === -1) && (M._status = 2, M._result = ne, te.status === void 0 && (te.status = "rejected", te.reason = ne));
        }
      ), M._status === -1 && (M._status = 0, M._result = te);
    }
    if (M._status === 1) return M._result.default;
    throw M._result;
  }
  var Y = typeof reportError == "function" ? reportError : function(M) {
    if (typeof window == "object" && typeof window.ErrorEvent == "function") {
      var X = new window.ErrorEvent("error", {
        bubbles: !0,
        cancelable: !0,
        message: typeof M == "object" && M !== null && typeof M.message == "string" ? String(M.message) : String(M),
        error: M
      });
      if (!window.dispatchEvent(X)) return;
    } else if (typeof process == "object" && typeof process.emit == "function") {
      process.emit("uncaughtException", M);
      return;
    }
    console.error(M);
  };
  function ge(M) {
    var X = z.T, te = {};
    te.types = X !== null ? X.types : null, z.T = te;
    try {
      var ne = M(), be = z.S;
      be !== null && be(te, ne), typeof ne == "object" && ne !== null && typeof ne.then == "function" && ne.then(B, Y);
    } catch (ve) {
      Y(ve);
    } finally {
      X !== null && te.types !== null && (X.types = te.types), z.T = X;
    }
  }
  function we(M) {
    var X = z.T;
    if (X !== null) {
      var te = X.types;
      te === null ? X.types = [M] : te.indexOf(M) === -1 && te.push(M);
    } else ge(we.bind(null, M));
  }
  var je = {
    map: F,
    forEach: function(M, X, te) {
      F(
        M,
        function() {
          X.apply(this, arguments);
        },
        te
      );
    },
    count: function(M) {
      var X = 0;
      return F(M, function() {
        X++;
      }), X;
    },
    toArray: function(M) {
      return F(M, function(X) {
        return X;
      }) || [];
    },
    only: function(M) {
      if (!W(M))
        throw Error(
          "React.Children.only expected to receive a single React element child."
        );
      return M;
    }
  };
  return Ee.Activity = h, Ee.Children = je, Ee.Component = A, Ee.Fragment = i, Ee.Profiler = s, Ee.PureComponent = N, Ee.StrictMode = c, Ee.Suspense = y, Ee.ViewTransition = E, Ee.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE = z, Ee.__COMPILER_RUNTIME = {
    __proto__: null,
    c: function(M) {
      return z.H.useMemoCache(M);
    }
  }, Ee.addTransitionType = we, Ee.cache = function(M) {
    return function() {
      return M.apply(null, arguments);
    };
  }, Ee.cacheSignal = function() {
    return null;
  }, Ee.cloneElement = function(M, X, te) {
    if (M == null)
      throw Error(
        "The argument must be a React element, but you passed " + M + "."
      );
    var ne = C({}, M.props), be = M.key;
    if (X != null)
      for (ve in X.key !== void 0 && (be = "" + X.key), X)
        !Z.call(X, ve) || ve === "key" || ve === "__self" || ve === "__source" || ve === "ref" && X.ref === void 0 || (ne[ve] = X[ve]);
    var ve = arguments.length - 2;
    if (ve === 1) ne.children = te;
    else if (1 < ve) {
      for (var ce = Array(ve), ie = 0; ie < ve; ie++)
        ce[ie] = arguments[ie + 2];
      ne.children = ce;
    }
    return le(M.type, be, ne);
  }, Ee.createContext = function(M) {
    return M = {
      $$typeof: m,
      _currentValue: M,
      _currentValue2: M,
      _threadCount: 0,
      Provider: null,
      Consumer: null
    }, M.Provider = M, M.Consumer = {
      $$typeof: d,
      _context: M
    }, M;
  }, Ee.createElement = function(M, X, te) {
    var ne, be = {}, ve = null;
    if (X != null)
      for (ne in X.key !== void 0 && (ve = "" + X.key), X)
        Z.call(X, ne) && ne !== "key" && ne !== "__self" && ne !== "__source" && (be[ne] = X[ne]);
    var ce = arguments.length - 2;
    if (ce === 1) be.children = te;
    else if (1 < ce) {
      for (var ie = Array(ce), se = 0; se < ce; se++)
        ie[se] = arguments[se + 2];
      be.children = ie;
    }
    if (M && M.defaultProps)
      for (ne in ce = M.defaultProps, ce)
        be[ne] === void 0 && (be[ne] = ce[ne]);
    return le(M, ve, be);
  }, Ee.createRef = function() {
    return { current: null };
  }, Ee.forwardRef = function(M) {
    return { $$typeof: v, render: M };
  }, Ee.isValidElement = W, Ee.lazy = function(M) {
    return {
      $$typeof: b,
      _payload: { _status: -1, _result: M },
      _init: $
    };
  }, Ee.memo = function(M, X) {
    return {
      $$typeof: g,
      type: M,
      compare: X === void 0 ? null : X
    };
  }, Ee.startTransition = ge, Ee.unstable_useCacheRefresh = function() {
    return z.H.useCacheRefresh();
  }, Ee.use = function(M) {
    return z.H.use(M);
  }, Ee.useActionState = function(M, X, te) {
    return z.H.useActionState(M, X, te);
  }, Ee.useCallback = function(M, X) {
    return z.H.useCallback(M, X);
  }, Ee.useContext = function(M) {
    return z.H.useContext(M);
  }, Ee.useDebugValue = function() {
  }, Ee.useDeferredValue = function(M, X) {
    return z.H.useDeferredValue(M, X);
  }, Ee.useEffect = function(M, X) {
    return z.H.useEffect(M, X);
  }, Ee.useEffectEvent = function(M) {
    return z.H.useEffectEvent(M);
  }, Ee.useId = function() {
    return z.H.useId();
  }, Ee.useImperativeHandle = function(M, X, te) {
    return z.H.useImperativeHandle(M, X, te);
  }, Ee.useInsertionEffect = function(M, X) {
    return z.H.useInsertionEffect(M, X);
  }, Ee.useLayoutEffect = function(M, X) {
    return z.H.useLayoutEffect(M, X);
  }, Ee.useMemo = function(M, X) {
    return z.H.useMemo(M, X);
  }, Ee.useOptimistic = function(M, X) {
    return z.H.useOptimistic(M, X);
  }, Ee.useReducer = function(M, X, te) {
    return z.H.useReducer(M, X, te);
  }, Ee.useRef = function(M) {
    return z.H.useRef(M);
  }, Ee.useState = function(M) {
    return z.H.useState(M);
  }, Ee.useSyncExternalStore = function(M, X, te) {
    return z.H.useSyncExternalStore(
      M,
      X,
      te
    );
  }, Ee.useTransition = function() {
    return z.H.useTransition();
  }, Ee.version = "19.3.1", Ee;
}
var oy;
function qd() {
  return oy || (oy = 1, nd.exports = Px()), nd.exports;
}
var f = qd();
const Un = /* @__PURE__ */ ub(f), Fl = /* @__PURE__ */ kx({
  __proto__: null,
  default: Un
}, [f]);
var ld = { exports: {} }, jr = {}, ad = { exports: {} }, od = {};
var ry;
function Gx() {
  return ry || (ry = 1, (function(a) {
    function o(L, ee) {
      var F = L.length;
      L.push(ee);
      e: for (; 0 < F; ) {
        var $ = F - 1 >>> 1, Y = L[$];
        if (0 < s(Y, ee))
          L[$] = ee, L[F] = Y, F = $;
        else break e;
      }
    }
    function i(L) {
      return L.length === 0 ? null : L[0];
    }
    function c(L) {
      if (L.length === 0) return null;
      var ee = L[0], F = L.pop();
      if (F !== ee) {
        L[0] = F;
        e: for (var $ = 0, Y = L.length, ge = Y >>> 1; $ < ge; ) {
          var we = 2 * ($ + 1) - 1, je = L[we], M = we + 1, X = L[M];
          if (0 > s(je, F))
            M < Y && 0 > s(X, je) ? (L[$] = X, L[M] = F, $ = M) : (L[$] = je, L[we] = F, $ = we);
          else if (M < Y && 0 > s(X, F))
            L[$] = X, L[M] = F, $ = M;
          else break e;
        }
      }
      return ee;
    }
    function s(L, ee) {
      var F = L.sortIndex - ee.sortIndex;
      return F !== 0 ? F : L.id - ee.id;
    }
    if (a.unstable_now = void 0, typeof performance == "object" && typeof performance.now == "function") {
      var d = performance;
      a.unstable_now = function() {
        return d.now();
      };
    } else {
      var m = Date, v = m.now();
      a.unstable_now = function() {
        return m.now() - v;
      };
    }
    var y = [], g = [], b = 1, h = null, E = 3, x = !1, T = !1, w = !1, C = !1, _ = typeof setTimeout == "function" ? setTimeout : null, A = typeof clearTimeout == "function" ? clearTimeout : null, R = typeof setImmediate < "u" ? setImmediate : null;
    function N(L) {
      for (var ee = i(g); ee !== null; ) {
        if (ee.callback === null) c(g);
        else if (ee.startTime <= L)
          c(g), ee.sortIndex = ee.expirationTime, o(y, ee);
        else break;
        ee = i(g);
      }
    }
    function q(L) {
      if (w = !1, N(L), !T)
        if (i(y) !== null)
          T = !0, P || (P = !0, W());
        else {
          var ee = i(g);
          ee !== null && ae(q, ee.startTime - L);
        }
    }
    var P = !1, B = -1, z = 5, Z = -1;
    function le() {
      return C ? !0 : !(a.unstable_now() - Z < z);
    }
    function J() {
      if (C = !1, P) {
        var L = a.unstable_now();
        Z = L;
        var ee = !0;
        try {
          e: {
            T = !1, w && (w = !1, A(B), B = -1), x = !0;
            var F = E;
            try {
              t: {
                for (N(L), h = i(y); h !== null && !(h.expirationTime > L && le()); ) {
                  var $ = h.callback;
                  if (typeof $ == "function") {
                    h.callback = null, E = h.priorityLevel;
                    var Y = $(
                      h.expirationTime <= L
                    );
                    if (L = a.unstable_now(), typeof Y == "function") {
                      h.callback = Y, N(L), ee = !0;
                      break t;
                    }
                    h === i(y) && c(y), N(L);
                  } else c(y);
                  h = i(y);
                }
                if (h !== null) ee = !0;
                else {
                  var ge = i(g);
                  ge !== null && ae(
                    q,
                    ge.startTime - L
                  ), ee = !1;
                }
              }
              break e;
            } finally {
              h = null, E = F, x = !1;
            }
            ee = void 0;
          }
        } finally {
          ee ? W() : P = !1;
        }
      }
    }
    var W;
    if (typeof R == "function")
      W = function() {
        R(J);
      };
    else if (typeof MessageChannel < "u") {
      var oe = new MessageChannel(), re = oe.port2;
      oe.port1.onmessage = J, W = function() {
        re.postMessage(null);
      };
    } else
      W = function() {
        _(J, 0);
      };
    function ae(L, ee) {
      B = _(function() {
        L(a.unstable_now());
      }, ee);
    }
    a.unstable_IdlePriority = 5, a.unstable_ImmediatePriority = 1, a.unstable_LowPriority = 4, a.unstable_NormalPriority = 3, a.unstable_Profiling = null, a.unstable_UserBlockingPriority = 2, a.unstable_cancelCallback = function(L) {
      L.callback = null;
    }, a.unstable_forceFrameRate = function(L) {
      0 > L || 125 < L ? console.error(
        "forceFrameRate takes a positive int between 0 and 125, forcing frame rates higher than 125 fps is not supported"
      ) : z = 0 < L ? Math.floor(1e3 / L) : 5;
    }, a.unstable_getCurrentPriorityLevel = function() {
      return E;
    }, a.unstable_next = function(L) {
      switch (E) {
        case 1:
        case 2:
        case 3:
          var ee = 3;
          break;
        default:
          ee = E;
      }
      var F = E;
      E = ee;
      try {
        return L();
      } finally {
        E = F;
      }
    }, a.unstable_requestPaint = function() {
      C = !0;
    }, a.unstable_runWithPriority = function(L, ee) {
      switch (L) {
        case 1:
        case 2:
        case 3:
        case 4:
        case 5:
          break;
        default:
          L = 3;
      }
      var F = E;
      E = L;
      try {
        return ee();
      } finally {
        E = F;
      }
    }, a.unstable_scheduleCallback = function(L, ee, F) {
      var $ = a.unstable_now();
      switch (typeof F == "object" && F !== null ? (F = F.delay, F = typeof F == "number" && 0 < F ? $ + F : $) : F = $, L) {
        case 1:
          var Y = -1;
          break;
        case 2:
          Y = 250;
          break;
        case 5:
          Y = 1073741823;
          break;
        case 4:
          Y = 1e4;
          break;
        default:
          Y = 5e3;
      }
      return Y = F + Y, L = {
        id: b++,
        callback: ee,
        priorityLevel: L,
        startTime: F,
        expirationTime: Y,
        sortIndex: -1
      }, F > $ ? (L.sortIndex = F, o(g, L), i(y) === null && L === i(g) && (w ? (A(B), B = -1) : w = !0, ae(q, F - $))) : (L.sortIndex = Y, o(y, L), T || x || (T = !0, P || (P = !0, W()))), L;
    }, a.unstable_shouldYield = le, a.unstable_wrapCallback = function(L) {
      var ee = E;
      return function() {
        var F = E;
        E = ee;
        try {
          return L.apply(this, arguments);
        } finally {
          E = F;
        }
      };
    };
  })(od)), od;
}
var iy;
function Ix() {
  return iy || (iy = 1, ad.exports = Gx()), ad.exports;
}
var rd = { exports: {} }, wt = {};
var cy;
function Vx() {
  if (cy) return wt;
  cy = 1;
  var a = qd();
  function o(b) {
    var h = "https://react.dev/errors/" + b;
    if (1 < arguments.length) {
      h += "?args[]=" + encodeURIComponent(arguments[1]);
      for (var E = 2; E < arguments.length; E++)
        h += "&args[]=" + encodeURIComponent(arguments[E]);
    }
    return "Minified React error #" + b + "; visit " + h + " for the full message or use the non-minified dev environment for full errors and additional helpful warnings.";
  }
  function i() {
  }
  var c = {
    d: {
      f: i,
      r: function() {
        throw Error(o(522));
      },
      D: i,
      C: i,
      L: i,
      m: i,
      X: i,
      S: i,
      M: i
    },
    p: 0,
    findDOMNode: null
  }, s = /* @__PURE__ */ Symbol.for("react.portal"), d = /* @__PURE__ */ Symbol.for("react.recoverable"), m = /* @__PURE__ */ Symbol.for("react.optimistic_key");
  function v(b, h, E) {
    var x = 3 < arguments.length && arguments[3] !== void 0 ? arguments[3] : null;
    return {
      $$typeof: s,
      key: x == null ? null : x === m ? m : "" + x,
      children: b,
      containerInfo: h,
      implementation: E
    };
  }
  var y = a.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  function g(b, h) {
    if (b === "font") return "";
    if (typeof h == "string")
      return h === "use-credentials" ? h : "";
  }
  return wt.__DOM_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE = c, wt.browser = function(b) {
    return { $$typeof: d, _reason: b };
  }, wt.createPortal = function(b, h) {
    var E = 2 < arguments.length && arguments[2] !== void 0 ? arguments[2] : null;
    if (!h || h.nodeType !== 1 && h.nodeType !== 9 && h.nodeType !== 11)
      throw Error(o(299));
    return v(b, h, null, E);
  }, wt.flushSync = function(b) {
    var h = y.T, E = c.p;
    try {
      if (y.T = null, c.p = 2, b) return b();
    } finally {
      y.T = h, c.p = E, c.d.f();
    }
  }, wt.preconnect = function(b, h) {
    typeof b == "string" && (h ? (h = h.crossOrigin, h = typeof h == "string" ? h === "use-credentials" ? h : "" : void 0) : h = null, c.d.C(b, h));
  }, wt.prefetchDNS = function(b) {
    typeof b == "string" && c.d.D(b);
  }, wt.preinit = function(b, h) {
    if (typeof b == "string" && h && typeof h.as == "string") {
      var E = h.as, x = g(E, h.crossOrigin), T = typeof h.integrity == "string" ? h.integrity : void 0, w = typeof h.fetchPriority == "string" ? h.fetchPriority : void 0;
      E === "style" ? c.d.S(
        b,
        typeof h.precedence == "string" ? h.precedence : void 0,
        {
          crossOrigin: x,
          integrity: T,
          fetchPriority: w
        }
      ) : E === "script" && c.d.X(b, {
        crossOrigin: x,
        integrity: T,
        fetchPriority: w,
        nonce: typeof h.nonce == "string" ? h.nonce : void 0
      });
    }
  }, wt.preinitModule = function(b, h) {
    if (typeof b == "string")
      if (typeof h == "object" && h !== null) {
        if (h.as == null || h.as === "script") {
          var E = g(
            h.as,
            h.crossOrigin
          );
          c.d.M(b, {
            crossOrigin: E,
            integrity: typeof h.integrity == "string" ? h.integrity : void 0,
            nonce: typeof h.nonce == "string" ? h.nonce : void 0,
            fetchPriority: typeof h.fetchPriority == "string" ? h.fetchPriority : void 0
          });
        }
      } else h == null && c.d.M(b);
  }, wt.preload = function(b, h) {
    if (typeof b == "string" && typeof h == "object" && h !== null && typeof h.as == "string") {
      var E = h.as, x = g(E, h.crossOrigin);
      c.d.L(b, E, {
        crossOrigin: x,
        integrity: typeof h.integrity == "string" ? h.integrity : void 0,
        nonce: typeof h.nonce == "string" ? h.nonce : void 0,
        type: typeof h.type == "string" ? h.type : void 0,
        fetchPriority: typeof h.fetchPriority == "string" ? h.fetchPriority : void 0,
        referrerPolicy: typeof h.referrerPolicy == "string" ? h.referrerPolicy : void 0,
        imageSrcSet: typeof h.imageSrcSet == "string" ? h.imageSrcSet : void 0,
        imageSizes: typeof h.imageSizes == "string" ? h.imageSizes : void 0,
        media: typeof h.media == "string" ? h.media : void 0
      });
    }
  }, wt.preloadModule = function(b, h) {
    if (typeof b == "string")
      if (h) {
        var E = g(h.as, h.crossOrigin);
        c.d.m(b, {
          as: typeof h.as == "string" && h.as !== "script" ? h.as : void 0,
          crossOrigin: E,
          integrity: typeof h.integrity == "string" ? h.integrity : void 0,
          nonce: typeof h.nonce == "string" ? h.nonce : void 0,
          fetchPriority: typeof h.fetchPriority == "string" ? h.fetchPriority : void 0
        });
      } else c.d.m(b);
  }, wt.requestFormReset = function(b) {
    c.d.r(b);
  }, wt.unstable_batchedUpdates = function(b, h) {
    return b(h);
  }, wt.useFormState = function(b, h, E) {
    return y.H.useFormState(b, h, E);
  }, wt.useFormStatus = function() {
    return y.H.useHostTransitionStatus();
  }, wt.version = "19.3.1", wt;
}
var uy;
function sb() {
  if (uy) return rd.exports;
  uy = 1;
  function a() {
    if (!(typeof __REACT_DEVTOOLS_GLOBAL_HOOK__ > "u" || typeof __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE != "function"))
      try {
        __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE(a);
      } catch (o) {
        console.error(o);
      }
  }
  return a(), rd.exports = Vx(), rd.exports;
}
var sy;
function Yx() {
  if (sy) return jr;
  sy = 1;
  var a = Ix(), o = qd(), i = sb();
  function c(e) {
    var t = "https://react.dev/errors/" + e;
    if (1 < arguments.length) {
      t += "?args[]=" + encodeURIComponent(arguments[1]);
      for (var n = 2; n < arguments.length; n++)
        t += "&args[]=" + encodeURIComponent(arguments[n]);
    }
    return "Minified React error #" + e + "; visit " + t + " for the full message or use the non-minified dev environment for full errors and additional helpful warnings.";
  }
  function s(e) {
    return !(!e || e.nodeType !== 1 && e.nodeType !== 9 && e.nodeType !== 11);
  }
  function d(e) {
    for (var t = e, n = t; n && !n.alternate; )
      t = n, (t.flags & 4098) !== 0 && (e = t.return), n = t.return;
    for (; t.return; ) t = t.return;
    return t.tag === 3 ? e : null;
  }
  function m(e) {
    if (e.tag === 13) {
      var t = e.memoizedState;
      if (t === null && (e = e.alternate, e !== null && (t = e.memoizedState)), t !== null) return t.dehydrated;
    }
    return null;
  }
  function v(e) {
    if (e.tag === 31) {
      var t = e.memoizedState;
      if (t === null && (e = e.alternate, e !== null && (t = e.memoizedState)), t !== null) return t.dehydrated;
    }
    return null;
  }
  function y(e) {
    if (d(e) !== e)
      throw Error(c(188));
  }
  function g(e) {
    var t = e.alternate;
    if (!t) {
      if (t = d(e), t === null) throw Error(c(188));
      return t !== e ? null : e;
    }
    for (var n = e, l = t; ; ) {
      var r = n.return;
      if (r === null) break;
      var u = r.alternate;
      if (u === null) {
        if (l = r.return, l !== null) {
          n = l;
          continue;
        }
        break;
      }
      if (r.child === u.child) {
        for (u = r.child; u; ) {
          if (u === n) return y(r), e;
          if (u === l) return y(r), t;
          u = u.sibling;
        }
        throw Error(c(188));
      }
      if (n.return !== l.return) n = r, l = u;
      else {
        for (var p = !1, S = r.child; S; ) {
          if (S === n) {
            p = !0, n = r, l = u;
            break;
          }
          if (S === l) {
            p = !0, l = r, n = u;
            break;
          }
          S = S.sibling;
        }
        if (!p) {
          for (S = u.child; S; ) {
            if (S === n) {
              p = !0, n = u, l = r;
              break;
            }
            if (S === l) {
              p = !0, l = u, n = r;
              break;
            }
            S = S.sibling;
          }
          if (!p) throw Error(c(189));
        }
      }
      if (n.alternate !== l) throw Error(c(190));
    }
    if (n.tag !== 3) throw Error(c(188));
    return n.stateNode.current === n ? e : t;
  }
  function b(e) {
    var t = e.tag;
    if (t === 5 || t === 26 || t === 27 || t === 6) return e;
    for (e = e.child; e !== null; ) {
      if (t = b(e), t !== null) return t;
      e = e.sibling;
    }
    return null;
  }
  function h(e, t, n, l, r, u) {
    for (; e !== null; ) {
      if ((e.tag === 5 || e.tag === 27 || e.tag === 6) && n(e, l, r, u) || (e.tag !== 22 || e.memoizedState === null) && (t || e.tag !== 5 && e.tag !== 27) && h(
        e.child,
        t,
        n,
        l,
        r,
        u
      ))
        return !0;
      e = e.sibling;
    }
    return !1;
  }
  function E(e) {
    for (e = e.return; e !== null; ) {
      if (e.tag === 3 || e.tag === 5 || e.tag === 27) return e;
      e = e.return;
    }
    return null;
  }
  function x(e) {
    var t = !1;
    for (e = e.return; e !== null && (e.tag === 4 && (t = !0), !(e.tag === 3 || e.tag === 5 || e.tag === 27)); )
      e = e.return;
    return t;
  }
  function T(e) {
    var t = [null, null], n = E(e);
    return n === null || w(
      t,
      e,
      n.child,
      { foundSelf: !1 }
    ), t;
  }
  function w(e, t, n, l) {
    for (; n !== null; ) {
      if (n === t) l.foundSelf = !0;
      else if (n.tag === 5 || n.tag === 27 || n.tag === 6) {
        if (l.foundSelf) return e[1] = n, !0;
        e[0] = n;
      } else if ((n.tag !== 22 || n.memoizedState === null) && w(
        e,
        t,
        n.child,
        l
      ))
        return !0;
      n = n.sibling;
    }
    return !1;
  }
  function C(e) {
    switch (e.tag) {
      case 5:
      case 27:
      case 6:
        return e.stateNode;
      case 3:
        return e.stateNode.containerInfo;
      default:
        throw Error(c(559));
    }
  }
  var _ = null, A = null;
  function R(e, t, n) {
    return e === n ? !0 : e === t ? (_ = e, !0) : !1;
  }
  function N(e, t, n) {
    return e === n ? (A = e, !1) : e === t ? (A !== null && (_ = e), !0) : !1;
  }
  function q(e) {
    if (e === null) return null;
    do
      e = e === null ? null : e.return;
    while (e && e.tag !== 5 && e.tag !== 27 && e.tag !== 3);
    return e || null;
  }
  function P(e, t, n) {
    for (var l = 0, r = e; r; r = n(r)) l++;
    r = 0;
    for (var u = t; u; u = n(u)) r++;
    for (; 0 < l - r; ) e = n(e), l--;
    for (; 0 < r - l; ) t = n(t), r--;
    for (; l--; ) {
      if (e === t || t !== null && e === t.alternate)
        return e;
      e = n(e), t = n(t);
    }
    return null;
  }
  var B = Object.assign, z = /* @__PURE__ */ Symbol.for("react.element"), Z = /* @__PURE__ */ Symbol.for("react.transitional.element"), le = /* @__PURE__ */ Symbol.for("react.portal"), J = /* @__PURE__ */ Symbol.for("react.fragment"), W = /* @__PURE__ */ Symbol.for("react.strict_mode"), oe = /* @__PURE__ */ Symbol.for("react.profiler"), re = /* @__PURE__ */ Symbol.for("react.consumer"), ae = /* @__PURE__ */ Symbol.for("react.context"), L = /* @__PURE__ */ Symbol.for("react.forward_ref"), ee = /* @__PURE__ */ Symbol.for("react.suspense"), F = /* @__PURE__ */ Symbol.for("react.suspense_list"), $ = /* @__PURE__ */ Symbol.for("react.memo"), Y = /* @__PURE__ */ Symbol.for("react.lazy"), ge = /* @__PURE__ */ Symbol.for("react.activity"), we = /* @__PURE__ */ Symbol.for("react.legacy_hidden"), je = /* @__PURE__ */ Symbol.for("react.memo_cache_sentinel"), M = /* @__PURE__ */ Symbol.for("react.view_transition"), X = /* @__PURE__ */ Symbol.for("react.recoverable"), te = Symbol.iterator;
  function ne(e) {
    return e === null || typeof e != "object" ? null : (e = te && e[te] || e["@@iterator"], typeof e == "function" ? e : null);
  }
  var be = /* @__PURE__ */ Symbol.for("react.client.reference");
  function ve(e) {
    if (e == null) return null;
    if (typeof e == "function")
      return e.$$typeof === be ? null : e.displayName || e.name || null;
    if (typeof e == "string") return e;
    switch (e) {
      case J:
        return "Fragment";
      case oe:
        return "Profiler";
      case W:
        return "StrictMode";
      case ee:
        return "Suspense";
      case F:
        return "SuspenseList";
      case ge:
        return "Activity";
      case M:
        return "ViewTransition";
    }
    if (typeof e == "object")
      switch (e.$$typeof) {
        case le:
          return "Portal";
        case ae:
          return e.displayName || "Context";
        case re:
          return (e._context.displayName || "Context") + ".Consumer";
        case L:
          var t = e.render;
          return e = e.displayName, e || (e = t.displayName || t.name || "", e = e !== "" ? "ForwardRef(" + e + ")" : "ForwardRef"), e;
        case $:
          return t = e.displayName || null, t !== null ? t : ve(e.type) || "Memo";
        case Y:
          t = e._payload, e = e._init;
          try {
            return ve(e(t));
          } catch {
          }
      }
    return null;
  }
  var ce = Array.isArray, ie = o.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE, se = i.__DOM_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE, ye = {
    pending: !1,
    data: null,
    method: null,
    action: null
  }, Ae = [], Le = -1;
  function zt(e) {
    return { current: e };
  }
  function tt(e) {
    0 > Le || (e.current = Ae[Le], Ae[Le] = null, Le--);
  }
  function Be(e, t) {
    Le++, Ae[Le] = e.current, e.current = t;
  }
  var En = zt(null), Go = zt(null), fl = zt(null), ti = zt(null);
  function ni(e, t) {
    switch (Be(fl, t), Be(Go, e), Be(En, null), t.nodeType) {
      case 9:
      case 11:
        e = (e = t.documentElement) && (e = e.namespaceURI) ? mg(e) : 0;
        break;
      default:
        if (e = t.tagName, t = t.namespaceURI)
          t = mg(t), e = vg(t, e);
        else
          switch (e) {
            case "svg":
              e = 1;
              break;
            case "math":
              e = 2;
              break;
            default:
              e = 0;
          }
    }
    tt(En), Be(En, e);
  }
  function La() {
    tt(En), tt(Go), tt(fl);
  }
  function Eu(e) {
    var t = e.memoizedState;
    t !== null && (wo._currentValue = t.memoizedState, Be(ti, e)), t = En.current;
    var n = vg(t, e.type);
    t !== n && (Be(Go, e), Be(En, n));
  }
  function li(e) {
    Go.current === e && (tt(En), tt(Go)), ti.current === e && (tt(ti), wo._currentValue = ye);
  }
  var Cu, Um;
  function dl(e) {
    if (Cu === void 0)
      try {
        throw Error();
      } catch (n) {
        var t = n.stack.trim().match(/\n( *(at )?)/);
        Cu = t && t[1] || "", Um = -1 < n.stack.indexOf(`
    at`) ? " (<anonymous>)" : -1 < n.stack.indexOf("@") ? "@unknown:0:0" : "";
      }
    return `
` + Cu + e + Um;
  }
  var xu = !1;
  function wu(e, t) {
    if (!e || xu) return "";
    xu = !0;
    var n = Error.prepareStackTrace;
    Error.prepareStackTrace = void 0;
    try {
      var l = {
        DetermineComponentFrameRoot: function() {
          try {
            if (t) {
              var Q = function() {
                throw Error();
              };
              if (Object.defineProperty(Q.prototype, "props", {
                set: function() {
                  throw Error();
                }
              }), typeof Reflect == "object" && Reflect.construct) {
                try {
                  Reflect.construct(Q, []);
                } catch (ue) {
                  var j = ue;
                }
                Reflect.construct(e, [], Q);
              } else {
                try {
                  Q.call();
                } catch (ue) {
                  j = ue;
                }
                Q = !1;
                try {
                  var I = Object.getOwnPropertyDescriptor(
                    e.prototype,
                    "props"
                  );
                  Object.defineProperty(e.prototype, "props", {
                    configurable: !0,
                    set: function() {
                      throw Error();
                    }
                  }), Q = !0, new e();
                } finally {
                  Q && (I !== void 0 ? Object.defineProperty(e.prototype, "props", I) : delete e.prototype.props);
                }
              }
            } else {
              try {
                throw Error();
              } catch (ue) {
                j = ue;
              }
              (Q = e()) && typeof Q.catch == "function" && Q.catch(function() {
              });
            }
          } catch (ue) {
            if (ue && j && typeof ue.stack == "string")
              return [ue.stack, j.stack];
          }
          return [null, null];
        }
      };
      l.DetermineComponentFrameRoot.displayName = "DetermineComponentFrameRoot";
      var r = Object.getOwnPropertyDescriptor(
        l.DetermineComponentFrameRoot,
        "name"
      );
      r && r.configurable && Object.defineProperty(
        l.DetermineComponentFrameRoot,
        "name",
        { value: "DetermineComponentFrameRoot" }
      );
      var u = l.DetermineComponentFrameRoot(), p = u[0], S = u[1];
      if (p && S) {
        var O = p.split(`
`), k = S.split(`
`);
        for (r = l = 0; l < O.length && !O[l].includes("DetermineComponentFrameRoot"); )
          l++;
        for (; r < k.length && !k[r].includes(
          "DetermineComponentFrameRoot"
        ); )
          r++;
        if (l === O.length || r === k.length)
          for (l = O.length - 1, r = k.length - 1; 1 <= l && 0 <= r && O[l] !== k[r]; )
            r--;
        for (; 1 <= l && 0 <= r; l--, r--)
          if (O[l] !== k[r]) {
            if (l !== 1 || r !== 1)
              do
                if (l--, r--, 0 > r || O[l] !== k[r]) {
                  var V = `
` + O[l].replace(" at new ", " at ");
                  return e.displayName && V.includes("<anonymous>") && (V = V.replace("<anonymous>", e.displayName)), V;
                }
              while (1 <= l && 0 <= r);
            break;
          }
      }
    } finally {
      xu = !1, Error.prepareStackTrace = n;
    }
    return (n = e ? e.displayName || e.name : "") ? dl(n) : "";
  }
  function VE(e, t) {
    switch (e.tag) {
      case 26:
      case 27:
      case 5:
        return dl(e.type);
      case 16:
        return dl("Lazy");
      case 13:
        return e.child !== t && t !== null ? dl("Suspense Fallback") : dl("Suspense");
      case 19:
        return dl("SuspenseList");
      case 0:
      case 15:
        return wu(e.type, !1);
      case 11:
        return wu(e.type.render, !1);
      case 1:
        return wu(e.type, !0);
      case 31:
        return dl("Activity");
      case 30:
        return dl("ViewTransition");
      default:
        return "";
    }
  }
  function jm(e) {
    try {
      var t = "", n = null;
      do
        t += VE(e, n), n = e, e = e.return;
      while (e);
      return t;
    } catch (l) {
      return `
Error generating stack: ` + l.message + `
` + l.stack;
    }
  }
  var Tu = Object.prototype.hasOwnProperty, _u = a.unstable_scheduleCallback, Ou = a.unstable_cancelCallback, YE = a.unstable_shouldYield, qE = a.unstable_requestPaint, It = a.unstable_now, XE = a.unstable_getCurrentPriorityLevel, Lm = a.unstable_ImmediatePriority, Hm = a.unstable_UserBlockingPriority, ai = a.unstable_NormalPriority, KE = a.unstable_LowPriority, Bm = a.unstable_IdlePriority, QE = a.log, ZE = a.unstable_setDisableYieldValue, Io = null, Vt = null;
  function ml(e) {
    if (typeof QE == "function" && ZE(e), Vt && typeof Vt.setStrictMode == "function")
      try {
        Vt.setStrictMode(Io, e);
      } catch {
      }
  }
  var Yt = Math.clz32 ? Math.clz32 : JE, FE = Math.log, $E = Math.LN2;
  function JE(e) {
    return e >>>= 0, e === 0 ? 32 : 31 - (FE(e) / $E | 0) | 0;
  }
  var oi = 256, ri = 262144, ii = 4194304;
  function na(e) {
    var t = e & 42;
    if (t !== 0) return t;
    switch (e & -e) {
      case 1:
        return 1;
      case 2:
        return 2;
      case 4:
        return 4;
      case 8:
        return 8;
      case 16:
        return 16;
      case 32:
        return 32;
      case 64:
        return 64;
      case 128:
        return 128;
      case 256:
      case 512:
      case 1024:
      case 2048:
      case 4096:
      case 8192:
      case 16384:
      case 32768:
      case 65536:
      case 131072:
        return e & -e;
      case 262144:
      case 524288:
      case 1048576:
      case 2097152:
        return e & 3932160;
      case 4194304:
      case 8388608:
      case 16777216:
      case 33554432:
        return e & 62914560;
      case 67108864:
        return 67108864;
      case 134217728:
        return 134217728;
      case 268435456:
        return 268435456;
      case 536870912:
        return 536870912;
      case 1073741824:
        return 0;
      default:
        return e;
    }
  }
  function ci(e, t, n) {
    var l = e.pendingLanes;
    if (l === 0) return 0;
    var r = 0, u = e.suspendedLanes, p = e.pingedLanes;
    e = e.warmLanes;
    var S = l & 134217727;
    return S !== 0 ? (l = S & ~u, l !== 0 ? r = na(l) : (p &= S, p !== 0 ? r = na(p) : n || (n = S & ~e, n !== 0 && (r = na(n))))) : (S = l & ~u, S !== 0 ? r = na(S) : p !== 0 ? r = na(p) : n || (n = l & ~e, n !== 0 && (r = na(n)))), r === 0 ? 0 : t !== 0 && t !== r && (t & u) === 0 && (u = r & -r, n = t & -t, u >= n || u === 32 && (n & 4194048) !== 0) ? t : r;
  }
  function Vo(e, t) {
    return (e.pendingLanes & ~(e.suspendedLanes & ~e.pingedLanes) & t) === 0;
  }
  function km(e, t) {
    (t & 8) !== 0 && (t |= t & 32);
    var n = e.entangledLanes;
    if (n !== 0)
      for (e = e.entanglements, n &= t; 0 < n; ) {
        var l = 31 - Yt(n), r = 1 << l;
        t |= e[l], n &= ~r;
      }
    return t;
  }
  function WE(e, t) {
    switch (e) {
      case 1:
      case 2:
      case 4:
      case 8:
      case 64:
        return t + 250;
      case 16:
      case 32:
      case 128:
      case 256:
      case 512:
      case 1024:
      case 2048:
      case 4096:
      case 8192:
      case 16384:
      case 32768:
      case 65536:
      case 131072:
      case 262144:
      case 524288:
      case 1048576:
      case 2097152:
        return t + 5e3;
      case 4194304:
      case 8388608:
      case 16777216:
      case 33554432:
        return -1;
      case 67108864:
      case 134217728:
      case 268435456:
      case 536870912:
      case 1073741824:
        return -1;
      default:
        return -1;
    }
  }
  function Pm() {
    var e = ii;
    return ii <<= 1, (ii & 62914560) === 0 && (ii = 4194304), e;
  }
  function Ru(e) {
    for (var t = [], n = 0; 31 > n; n++) t.push(e);
    return t;
  }
  function Yo(e, t) {
    e.pendingLanes |= t, t !== 268435456 && (e.suspendedLanes = 0, e.pingedLanes = 0, e.warmLanes = 0);
  }
  function eC(e, t, n, l, r, u) {
    var p = e.pendingLanes;
    e.pendingLanes = n, e.suspendedLanes = 0, e.pingedLanes = 0, e.warmLanes = 0, e.expiredLanes &= n, e.entangledLanes &= n, e.errorRecoveryDisabledLanes &= n, e.shellSuspendCounter = 0;
    var S = e.entanglements, O = e.expirationTimes, k = e.hiddenUpdates;
    for (n = p & ~n; 0 < n; ) {
      var V = 31 - Yt(n), Q = 1 << V;
      S[V] = 0, O[V] = -1;
      var j = k[V];
      if (j !== null)
        for (k[V] = null, V = 0; V < j.length; V++) {
          var I = j[V];
          I !== null && (I.lane &= -536870913);
        }
      n &= ~Q;
    }
    l !== 0 && Gm(e, l, 0), u !== 0 && r === 0 && e.tag !== 0 && (e.suspendedLanes |= u & ~(p & ~t));
  }
  function Gm(e, t, n) {
    e.pendingLanes |= t, e.suspendedLanes &= ~t;
    var l = 31 - Yt(t);
    e.entangledLanes |= t, e.entanglements[l] = e.entanglements[l] | 1073741824 | n & 261930;
  }
  function Im(e, t) {
    var n = e.entangledLanes |= t;
    for (e = e.entanglements; n; ) {
      var l = 31 - Yt(n), r = 1 << l;
      r & t | e[l] & t && (e[l] |= t), n &= ~r;
    }
  }
  function Vm(e, t) {
    var n = t & -t;
    return n = (n & 42) !== 0 ? 1 : Au(n), (n & (e.suspendedLanes | t)) !== 0 ? 0 : n;
  }
  function Au(e) {
    switch (e) {
      case 2:
        e = 1;
        break;
      case 8:
        e = 4;
        break;
      case 32:
        e = 16;
        break;
      case 256:
      case 512:
      case 1024:
      case 2048:
      case 4096:
      case 8192:
      case 16384:
      case 32768:
      case 65536:
      case 131072:
      case 262144:
      case 524288:
      case 1048576:
      case 2097152:
      case 4194304:
      case 8388608:
      case 16777216:
      case 33554432:
        e = 128;
        break;
      case 268435456:
        e = 134217728;
        break;
      default:
        e = 0;
    }
    return e;
  }
  function Nu(e) {
    return e &= -e, 2 < e ? 8 < e ? (e & 134217727) !== 0 ? 32 : 268435456 : 8 : 2;
  }
  function Ym() {
    var e = se.p;
    return e !== 0 ? e : (e = window.event, e === void 0 ? 32 : $g(e.type));
  }
  function qm(e, t) {
    var n = se.p;
    try {
      return se.p = e, t();
    } finally {
      se.p = n;
    }
  }
  var Gn = Math.random().toString(36).slice(2), yt = "__reactFiber$" + Gn, Ut = "__reactProps$" + Gn, Ha = "__reactContainer$" + Gn, Xm = "__reactEvents$" + Gn, tC = "__reactListeners$" + Gn, nC = "__reactHandles$" + Gn, Km = "__reactResources$" + Gn, qo = "__reactMarker$" + Gn, ui = "__reactLoad$" + Gn;
  function si(e) {
    delete e[yt], delete e[Ut], delete e[tC], delete e[nC];
  }
  function la(e) {
    var t;
    if (t = e[yt]) return t;
    for (var n = e.parentNode; n; ) {
      if (t = n[Ha] || n[yt]) {
        if (n = t.alternate, t.child !== null || n !== null && n.child !== null)
          for (e = Mg(e); e !== null; ) {
            if (n = e[yt]) return n;
            e = Mg(e);
          }
        return t;
      }
      e = n, n = e.parentNode;
    }
    return null;
  }
  function Ba(e) {
    if (e = e[yt] || e[Ha]) {
      var t = e.tag;
      if (t === 5 || t === 6 || t === 13 || t === 31 || t === 26 || t === 27 || t === 3)
        return e;
    }
    return null;
  }
  function Xo(e) {
    var t = e.tag;
    if (t === 5 || t === 26 || t === 27 || t === 6) return e.stateNode;
    throw Error(c(33));
  }
  function ka(e) {
    var t = e[Km];
    return t || (t = e[Km] = { hoistableStyles: /* @__PURE__ */ new Map(), hoistableScripts: /* @__PURE__ */ new Map() }), t;
  }
  function mt(e) {
    e[qo] = !0;
  }
  function Qm(e) {
    e[ui] = void 0;
  }
  var Zm = /* @__PURE__ */ new Set(), Fm = {};
  function aa(e, t) {
    Pa(e, t), Pa(e + "Capture", t);
  }
  function Pa(e, t) {
    for (Fm[e] = t, e = 0; e < t.length; e++)
      Zm.add(t[e]);
  }
  var lC = RegExp(
    "^[:A-Z_a-z\\u00C0-\\u00D6\\u00D8-\\u00F6\\u00F8-\\u02FF\\u0370-\\u037D\\u037F-\\u1FFF\\u200C-\\u200D\\u2070-\\u218F\\u2C00-\\u2FEF\\u3001-\\uD7FF\\uF900-\\uFDCF\\uFDF0-\\uFFFD][:A-Z_a-z\\u00C0-\\u00D6\\u00D8-\\u00F6\\u00F8-\\u02FF\\u0370-\\u037D\\u037F-\\u1FFF\\u200C-\\u200D\\u2070-\\u218F\\u2C00-\\u2FEF\\u3001-\\uD7FF\\uF900-\\uFDCF\\uFDF0-\\uFFFD\\-.0-9\\u00B7\\u0300-\\u036F\\u203F-\\u2040]*$"
  ), $m = {}, Jm = {};
  function aC(e) {
    return Tu.call(Jm, e) ? !0 : Tu.call($m, e) ? !1 : lC.test(e) ? Jm[e] = !0 : ($m[e] = !0, !1);
  }
  var Ue = !1;
  function Wm() {
    var e = Ue;
    return Ue = !1, e;
  }
  function fi(e, t, n) {
    if (aC(t))
      if (n === null) e.removeAttribute(t);
      else {
        switch (typeof n) {
          case "undefined":
          case "function":
          case "symbol":
            e.removeAttribute(t);
            return;
          case "boolean":
            var l = t.toLowerCase().slice(0, 5);
            if (l !== "data-" && l !== "aria-") {
              e.removeAttribute(t);
              return;
            }
        }
        e.setAttribute(t, n);
      }
  }
  function di(e, t, n) {
    if (n === null) e.removeAttribute(t);
    else {
      switch (typeof n) {
        case "undefined":
        case "function":
        case "symbol":
        case "boolean":
          e.removeAttribute(t);
          return;
      }
      e.setAttribute(t, n);
    }
  }
  function In(e, t, n, l) {
    if (l === null) e.removeAttribute(n);
    else {
      switch (typeof l) {
        case "undefined":
        case "function":
        case "symbol":
        case "boolean":
          e.removeAttribute(n);
          return;
      }
      e.setAttributeNS(t, n, l);
    }
  }
  function qt(e) {
    switch (typeof e) {
      case "bigint":
      case "boolean":
      case "number":
      case "string":
      case "undefined":
        return e;
      case "object":
        return e;
      default:
        return "";
    }
  }
  function ev(e) {
    var t = e.type;
    return (e = e.nodeName) && e.toLowerCase() === "input" && (t === "checkbox" || t === "radio");
  }
  function oC(e, t, n) {
    var l = Object.getOwnPropertyDescriptor(
      e.constructor.prototype,
      t
    );
    if (!e.hasOwnProperty(t) && typeof l < "u" && typeof l.get == "function" && typeof l.set == "function") {
      var r = l.get, u = l.set;
      return Object.defineProperty(e, t, {
        configurable: !0,
        get: function() {
          return r.call(this);
        },
        set: function(p) {
          n = "" + p, u.call(this, p);
        }
      }), Object.defineProperty(e, t, {
        enumerable: l.enumerable
      }), {
        getValue: function() {
          return n;
        },
        setValue: function(p) {
          n = "" + p;
        },
        stopTracking: function() {
          e._valueTracker = null, delete e[t];
        }
      };
    }
  }
  function Mu(e) {
    if (!e._valueTracker) {
      var t = ev(e) ? "checked" : "value";
      e._valueTracker = oC(
        e,
        t,
        "" + e[t]
      );
    }
  }
  function tv(e) {
    if (!e) return !1;
    var t = e._valueTracker;
    if (!t) return !0;
    var n = t.getValue(), l = "";
    return e && (l = ev(e) ? e.checked ? "true" : "false" : e.value), e = l, e !== n ? (t.setValue(e), !0) : !1;
  }
  var rC = /[\n"\\]/g;
  function tn(e) {
    return e.replace(
      rC,
      function(t) {
        return "\\" + t.charCodeAt(0).toString(16) + " ";
      }
    );
  }
  function Du(e, t, n, l, r, u, p, S) {
    e.name = "", p != null && typeof p != "function" && typeof p != "symbol" && typeof p != "boolean" ? e.type = p : e.removeAttribute("type"), t != null ? p === "number" ? (t === 0 && e.value === "" || e.value != t) && (e.value = "" + qt(t)) : e.value !== "" + qt(t) && (e.value = "" + qt(t)) : p !== "submit" && p !== "reset" || e.removeAttribute("value"), t != null ? p === "number" && e.value == t ? zu(e, qt(e.value)) : zu(e, qt(t)) : n != null ? zu(e, qt(n)) : l != null && e.removeAttribute("value"), r == null && u != null && (e.defaultChecked = !!u), r != null && (e.checked = r && typeof r != "function" && typeof r != "symbol"), S != null && typeof S != "function" && typeof S != "symbol" && typeof S != "boolean" ? e.name = "" + qt(S) : e.removeAttribute("name");
  }
  function nv(e, t, n, l, r, u, p, S) {
    if (u != null && typeof u != "function" && typeof u != "symbol" && typeof u != "boolean" && (e.type = u), t != null || n != null) {
      if (!(u !== "submit" && u !== "reset" || t != null)) {
        Mu(e);
        return;
      }
      n = n != null ? "" + qt(n) : "", t = t != null ? "" + qt(t) : n, S || t === e.value || (e.value = t), e.defaultValue = t;
    }
    l = l ?? r, l = typeof l != "function" && typeof l != "symbol" && !!l, e.checked = S ? e.checked : !!l, e.defaultChecked = !!l, p != null && typeof p != "function" && typeof p != "symbol" && typeof p != "boolean" && (e.name = p), Mu(e);
  }
  function zu(e, t) {
    e.defaultValue !== "" + t && (e.defaultValue = "" + t);
  }
  function Ga(e, t, n, l) {
    if (e = e.options, t) {
      t = {};
      for (var r = 0; r < n.length; r++)
        t["$" + n[r]] = !0;
      for (n = 0; n < e.length; n++)
        r = t.hasOwnProperty("$" + e[n].value), e[n].selected !== r && (e[n].selected = r), r && l && (e[n].defaultSelected = !0);
    } else {
      for (n = "" + qt(n), t = null, r = 0; r < e.length; r++) {
        if (e[r].value === n) {
          e[r].selected = !0, l && (e[r].defaultSelected = !0);
          return;
        }
        t !== null || e[r].disabled || (t = e[r]);
      }
      t !== null && (t.selected = !0);
    }
  }
  function lv(e, t, n) {
    if (t != null && (t = "" + qt(t), t !== e.value && (e.value = t), n == null)) {
      e.defaultValue !== t && (e.defaultValue = t);
      return;
    }
    e.defaultValue = n != null ? "" + qt(n) : "";
  }
  function av(e, t, n, l) {
    if (t == null) {
      if (l != null) {
        if (n != null) throw Error(c(92));
        if (ce(l)) {
          if (1 < l.length) throw Error(c(93));
          l = l[0];
        }
        n = l;
      }
      n == null && (n = ""), t = n;
    }
    n = qt(t), e.defaultValue = n, l = e.textContent, l === n && l !== "" && l !== null && (e.value = l), Mu(e);
  }
  function Ia(e, t) {
    if (t) {
      var n = e.firstChild;
      if (n && n === e.lastChild && n.nodeType === 3) {
        n.nodeValue = t;
        return;
      }
    }
    e.textContent = t;
  }
  var iC = new Set(
    "animationIterationCount aspectRatio borderImageOutset borderImageSlice borderImageWidth boxFlex boxFlexGroup boxOrdinalGroup columnCount columns flex flexGrow flexPositive flexShrink flexNegative flexOrder gridArea gridRow gridRowEnd gridRowSpan gridRowStart gridColumn gridColumnEnd gridColumnSpan gridColumnStart fontWeight lineClamp lineHeight opacity order orphans scale tabSize widows zIndex zoom fillOpacity floodOpacity stopOpacity strokeDasharray strokeDashoffset strokeMiterlimit strokeOpacity strokeWidth MozAnimationIterationCount MozBoxFlex MozBoxFlexGroup MozLineClamp msAnimationIterationCount msFlex msZoom msFlexGrow msFlexNegative msFlexOrder msFlexPositive msFlexShrink msGridColumn msGridColumnSpan msGridRow msGridRowSpan WebkitAnimationIterationCount WebkitBoxFlex WebKitBoxFlexGroup WebkitBoxOrdinalGroup WebkitColumnCount WebkitColumns WebkitFlex WebkitFlexGrow WebkitFlexPositive WebkitFlexShrink WebkitLineClamp".split(
      " "
    )
  );
  function ov(e, t, n) {
    var l = t.indexOf("--") === 0;
    n == null || typeof n == "boolean" || n === "" ? l ? e.setProperty(t, "") : t === "float" ? e.cssFloat = "" : e[t] = "" : l ? e.setProperty(t, n) : typeof n != "number" || n === 0 || iC.has(t) ? t === "float" ? e.cssFloat = n : e[t] = ("" + n).trim() : e[t] = n + "px";
  }
  function rv(e, t, n) {
    if (t != null && typeof t != "object")
      throw Error(c(62));
    if (e = e.style, n != null) {
      for (var l in n)
        !n.hasOwnProperty(l) || t != null && t.hasOwnProperty(l) || (l.indexOf("--") === 0 ? e.setProperty(l, "") : l === "float" ? e.cssFloat = "" : e[l] = "", Ue = !0);
      for (var r in t)
        l = t[r], t.hasOwnProperty(r) && n[r] !== l && (ov(e, r, l), Ue = !0);
    } else
      for (var u in t)
        t.hasOwnProperty(u) && ov(e, u, t[u]);
  }
  function Uu(e) {
    if (e.indexOf("-") === -1) return !1;
    switch (e) {
      case "annotation-xml":
      case "color-profile":
      case "font-face":
      case "font-face-src":
      case "font-face-uri":
      case "font-face-format":
      case "font-face-name":
      case "missing-glyph":
        return !1;
      default:
        return !0;
    }
  }
  var cC = /* @__PURE__ */ new Map([
    ["acceptCharset", "accept-charset"],
    ["htmlFor", "for"],
    ["httpEquiv", "http-equiv"],
    ["crossOrigin", "crossorigin"],
    ["accentHeight", "accent-height"],
    ["alignmentBaseline", "alignment-baseline"],
    ["arabicForm", "arabic-form"],
    ["baselineShift", "baseline-shift"],
    ["capHeight", "cap-height"],
    ["clipPath", "clip-path"],
    ["clipRule", "clip-rule"],
    ["colorInterpolation", "color-interpolation"],
    ["colorInterpolationFilters", "color-interpolation-filters"],
    ["colorProfile", "color-profile"],
    ["colorRendering", "color-rendering"],
    ["dominantBaseline", "dominant-baseline"],
    ["enableBackground", "enable-background"],
    ["fillOpacity", "fill-opacity"],
    ["fillRule", "fill-rule"],
    ["floodColor", "flood-color"],
    ["floodOpacity", "flood-opacity"],
    ["fontFamily", "font-family"],
    ["fontSize", "font-size"],
    ["fontSizeAdjust", "font-size-adjust"],
    ["fontStretch", "font-stretch"],
    ["fontStyle", "font-style"],
    ["fontVariant", "font-variant"],
    ["fontWeight", "font-weight"],
    ["glyphName", "glyph-name"],
    ["glyphOrientationHorizontal", "glyph-orientation-horizontal"],
    ["glyphOrientationVertical", "glyph-orientation-vertical"],
    ["horizAdvX", "horiz-adv-x"],
    ["horizOriginX", "horiz-origin-x"],
    ["imageRendering", "image-rendering"],
    ["letterSpacing", "letter-spacing"],
    ["lightingColor", "lighting-color"],
    ["markerEnd", "marker-end"],
    ["markerMid", "marker-mid"],
    ["markerStart", "marker-start"],
    ["maskType", "mask-type"],
    ["overlinePosition", "overline-position"],
    ["overlineThickness", "overline-thickness"],
    ["paintOrder", "paint-order"],
    ["panose-1", "panose-1"],
    ["pointerEvents", "pointer-events"],
    ["renderingIntent", "rendering-intent"],
    ["shapeRendering", "shape-rendering"],
    ["stopColor", "stop-color"],
    ["stopOpacity", "stop-opacity"],
    ["strikethroughPosition", "strikethrough-position"],
    ["strikethroughThickness", "strikethrough-thickness"],
    ["strokeDasharray", "stroke-dasharray"],
    ["strokeDashoffset", "stroke-dashoffset"],
    ["strokeLinecap", "stroke-linecap"],
    ["strokeLinejoin", "stroke-linejoin"],
    ["strokeMiterlimit", "stroke-miterlimit"],
    ["strokeOpacity", "stroke-opacity"],
    ["strokeWidth", "stroke-width"],
    ["textAnchor", "text-anchor"],
    ["textDecoration", "text-decoration"],
    ["textRendering", "text-rendering"],
    ["transformOrigin", "transform-origin"],
    ["underlinePosition", "underline-position"],
    ["underlineThickness", "underline-thickness"],
    ["unicodeBidi", "unicode-bidi"],
    ["unicodeRange", "unicode-range"],
    ["unitsPerEm", "units-per-em"],
    ["vAlphabetic", "v-alphabetic"],
    ["vHanging", "v-hanging"],
    ["vIdeographic", "v-ideographic"],
    ["vMathematical", "v-mathematical"],
    ["vectorEffect", "vector-effect"],
    ["vertAdvY", "vert-adv-y"],
    ["vertOriginX", "vert-origin-x"],
    ["vertOriginY", "vert-origin-y"],
    ["wordSpacing", "word-spacing"],
    ["writingMode", "writing-mode"],
    ["xmlnsXlink", "xmlns:xlink"],
    ["xHeight", "x-height"]
  ]), uC = /^[\u0000-\u001F ]*j[\r\n\t]*a[\r\n\t]*v[\r\n\t]*a[\r\n\t]*s[\r\n\t]*c[\r\n\t]*r[\r\n\t]*i[\r\n\t]*p[\r\n\t]*t[\r\n\t]*:/i;
  function mi(e) {
    return uC.test("" + e) ? "javascript:throw new Error('React has blocked a javascript: URL as a security precaution.')" : e;
  }
  function Cn() {
  }
  var ju = null;
  function Lu(e) {
    return e = e.target || e.srcElement || window, e.correspondingUseElement && (e = e.correspondingUseElement), e.nodeType === 3 ? e.parentNode : e;
  }
  var Va = null, Ya = null;
  function iv(e) {
    var t = Ba(e);
    if (t && (e = t.stateNode)) {
      var n = e[Ut] || null;
      e: switch (e = t.stateNode, t.type) {
        case "input":
          if (Du(
            e,
            n.value,
            n.defaultValue,
            n.defaultValue,
            n.checked,
            n.defaultChecked,
            n.type,
            n.name
          ), t = n.name, n.type === "radio" && t != null) {
            for (n = e; n.parentNode; ) n = n.parentNode;
            for (n = n.querySelectorAll(
              'input[name="' + tn(
                "" + t
              ) + '"][type="radio"]'
            ), t = 0; t < n.length; t++) {
              var l = n[t];
              if (l !== e && l.form === e.form) {
                var r = l[Ut] || null;
                if (!r) throw Error(c(90));
                Du(
                  l,
                  r.value,
                  r.defaultValue,
                  r.defaultValue,
                  r.checked,
                  r.defaultChecked,
                  r.type,
                  r.name
                );
              }
            }
            for (t = 0; t < n.length; t++)
              l = n[t], l.form === e.form && tv(l);
          }
          break e;
        case "textarea":
          lv(e, n.value, n.defaultValue);
          break e;
        case "select":
          t = n.value, t != null && Ga(e, !!n.multiple, t, !1);
      }
    }
  }
  var Hu = !1;
  function cv(e, t, n) {
    if (Hu) return e(t, n);
    Hu = !0;
    try {
      var l = e(t);
      return l;
    } finally {
      if (Hu = !1, (Va !== null || Ya !== null) && (mc(), Va && (t = Va, e = Ya, Ya = Va = null, iv(t), e)))
        for (t = 0; t < e.length; t++) iv(e[t]);
    }
  }
  function Ko(e, t) {
    var n = e.stateNode;
    if (n === null) return null;
    var l = n[Ut] || null;
    if (l === null) return null;
    n = l[t];
    e: switch (t) {
      case "onClick":
      case "onClickCapture":
      case "onDoubleClick":
      case "onDoubleClickCapture":
      case "onMouseDown":
      case "onMouseDownCapture":
      case "onMouseMove":
      case "onMouseMoveCapture":
      case "onMouseUp":
      case "onMouseUpCapture":
      case "onMouseEnter":
        (l = !l.disabled) || (e = e.type, l = !(e === "button" || e === "input" || e === "select" || e === "textarea")), e = !l;
        break e;
      default:
        e = !1;
    }
    if (e) return null;
    if (n && typeof n != "function")
      throw Error(
        c(231, t, typeof n)
      );
    return n;
  }
  var Vn = !(typeof window > "u" || typeof window.document > "u" || typeof window.document.createElement > "u"), Bu = !1;
  if (Vn)
    try {
      var Qo = {};
      Object.defineProperty(Qo, "passive", {
        get: function() {
          Bu = !0;
        }
      }), window.addEventListener("test", Qo, Qo), window.removeEventListener("test", Qo, Qo);
    } catch {
      Bu = !1;
    }
  var vl = null, ku = null, vi = null;
  function uv() {
    if (vi) return vi;
    var e, t = ku, n = t.length, l, r = "value" in vl ? vl.value : vl.textContent, u = r.length;
    for (e = 0; e < n && t[e] === r[e]; e++) ;
    var p = n - e;
    for (l = 1; l <= p && t[n - l] === r[u - l]; l++) ;
    return vi = r.slice(e, 1 < l ? 1 - l : void 0);
  }
  function pi(e) {
    var t = e.keyCode;
    return "charCode" in e ? (e = e.charCode, e === 0 && t === 13 && (e = 13)) : e = t, e === 10 && (e = 13), 32 <= e || e === 13 ? e : 0;
  }
  function hi() {
    return !0;
  }
  function sv() {
    return !1;
  }
  function Ot(e) {
    function t(n, l, r, u, p) {
      this._reactName = n, this._targetInst = r, this.type = l, this.nativeEvent = u, this.target = p, this.currentTarget = null;
      for (var S in e)
        e.hasOwnProperty(S) && (n = e[S], this[S] = n ? n(u) : u[S]);
      return this.isDefaultPrevented = (u.defaultPrevented != null ? u.defaultPrevented : u.returnValue === !1) ? hi : sv, this.isPropagationStopped = sv, this;
    }
    return B(t.prototype, {
      preventDefault: function() {
        this.defaultPrevented = !0;
        var n = this.nativeEvent;
        n && (n.preventDefault ? n.preventDefault() : typeof n.returnValue != "unknown" && (n.returnValue = !1), this.isDefaultPrevented = hi);
      },
      stopPropagation: function() {
        var n = this.nativeEvent;
        n && (n.stopPropagation ? n.stopPropagation() : typeof n.cancelBubble != "unknown" && (n.cancelBubble = !0), this.isPropagationStopped = hi);
      },
      persist: function() {
      },
      isPersistent: hi
    }), t;
  }
  var pl = {
    eventPhase: 0,
    bubbles: 0,
    cancelable: 0,
    timeStamp: function(e) {
      return e.timeStamp || Date.now();
    },
    defaultPrevented: 0,
    isTrusted: 0
  }, gi = Ot(pl), Zo = B({}, pl, { view: 0, detail: 0 }), sC = Ot(Zo), Pu, Gu, Fo, yi = B({}, Zo, {
    screenX: 0,
    screenY: 0,
    clientX: 0,
    clientY: 0,
    pageX: 0,
    pageY: 0,
    ctrlKey: 0,
    shiftKey: 0,
    altKey: 0,
    metaKey: 0,
    getModifierState: Vu,
    button: 0,
    buttons: 0,
    relatedTarget: function(e) {
      return e.relatedTarget === void 0 ? e.fromElement === e.srcElement ? e.toElement : e.fromElement : e.relatedTarget;
    },
    movementX: function(e) {
      return "movementX" in e ? e.movementX : (e !== Fo && (Fo && e.type === "mousemove" ? (Pu = e.screenX - Fo.screenX, Gu = e.screenY - Fo.screenY) : Gu = Pu = 0, Fo = e), Pu);
    },
    movementY: function(e) {
      return "movementY" in e ? e.movementY : Gu;
    }
  }), fv = Ot(yi), fC = B({}, yi, { dataTransfer: 0 }), dC = Ot(fC), mC = B({}, Zo, { relatedTarget: 0 }), Iu = Ot(mC), vC = B({}, pl, {
    animationName: 0,
    elapsedTime: 0,
    pseudoElement: 0
  }), pC = Ot(vC), hC = B({}, pl, {
    clipboardData: function(e) {
      return "clipboardData" in e ? e.clipboardData : window.clipboardData;
    }
  }), gC = Ot(hC), yC = B({}, pl, { data: 0 }), dv = Ot(yC), bC = {
    Esc: "Escape",
    Spacebar: " ",
    Left: "ArrowLeft",
    Up: "ArrowUp",
    Right: "ArrowRight",
    Down: "ArrowDown",
    Del: "Delete",
    Win: "OS",
    Menu: "ContextMenu",
    Apps: "ContextMenu",
    Scroll: "ScrollLock",
    MozPrintableKey: "Unidentified"
  }, SC = {
    8: "Backspace",
    9: "Tab",
    12: "Clear",
    13: "Enter",
    16: "Shift",
    17: "Control",
    18: "Alt",
    19: "Pause",
    20: "CapsLock",
    27: "Escape",
    32: " ",
    33: "PageUp",
    34: "PageDown",
    35: "End",
    36: "Home",
    37: "ArrowLeft",
    38: "ArrowUp",
    39: "ArrowRight",
    40: "ArrowDown",
    45: "Insert",
    46: "Delete",
    112: "F1",
    113: "F2",
    114: "F3",
    115: "F4",
    116: "F5",
    117: "F6",
    118: "F7",
    119: "F8",
    120: "F9",
    121: "F10",
    122: "F11",
    123: "F12",
    144: "NumLock",
    145: "ScrollLock",
    224: "Meta"
  }, EC = {
    Alt: "altKey",
    Control: "ctrlKey",
    Meta: "metaKey",
    Shift: "shiftKey"
  };
  function CC(e) {
    var t = this.nativeEvent;
    return t.getModifierState ? t.getModifierState(e) : (e = EC[e]) ? !!t[e] : !1;
  }
  function Vu() {
    return CC;
  }
  var xC = B({}, Zo, {
    key: function(e) {
      if (e.key) {
        var t = bC[e.key] || e.key;
        if (t !== "Unidentified") return t;
      }
      return e.type === "keypress" ? (e = pi(e), e === 13 ? "Enter" : String.fromCharCode(e)) : e.type === "keydown" || e.type === "keyup" ? SC[e.keyCode] || "Unidentified" : "";
    },
    code: 0,
    location: 0,
    ctrlKey: 0,
    shiftKey: 0,
    altKey: 0,
    metaKey: 0,
    repeat: 0,
    locale: 0,
    getModifierState: Vu,
    charCode: function(e) {
      return e.type === "keypress" ? pi(e) : 0;
    },
    keyCode: function(e) {
      return e.type === "keydown" || e.type === "keyup" ? e.keyCode : 0;
    },
    which: function(e) {
      return e.type === "keypress" ? pi(e) : e.type === "keydown" || e.type === "keyup" ? e.keyCode : 0;
    }
  }), wC = Ot(xC), TC = B({}, yi, {
    pointerId: 0,
    width: 0,
    height: 0,
    pressure: 0,
    tangentialPressure: 0,
    tiltX: 0,
    tiltY: 0,
    twist: 0,
    pointerType: 0,
    isPrimary: 0
  }), mv = Ot(TC), _C = B({}, pl, { submitter: 0 }), OC = Ot(_C), RC = B({}, Zo, {
    touches: 0,
    targetTouches: 0,
    changedTouches: 0,
    altKey: 0,
    metaKey: 0,
    ctrlKey: 0,
    shiftKey: 0,
    getModifierState: Vu
  }), AC = Ot(RC), NC = B({}, pl, {
    propertyName: 0,
    elapsedTime: 0,
    pseudoElement: 0
  }), MC = Ot(NC), DC = B({}, yi, {
    deltaX: function(e) {
      return "deltaX" in e ? e.deltaX : "wheelDeltaX" in e ? -e.wheelDeltaX : 0;
    },
    deltaY: function(e) {
      return "deltaY" in e ? e.deltaY : "wheelDeltaY" in e ? -e.wheelDeltaY : "wheelDelta" in e ? -e.wheelDelta : 0;
    },
    deltaZ: 0,
    deltaMode: 0
  }), zC = Ot(DC), UC = B({}, pl, {
    newState: 0,
    oldState: 0,
    source: 0
  }), jC = Ot(UC), LC = [9, 13, 27, 32], Yu = Vn && "CompositionEvent" in window, $o = null;
  Vn && "documentMode" in document && ($o = document.documentMode);
  var HC = Vn && "TextEvent" in window && !$o, vv = Vn && (!Yu || $o && 8 < $o && 11 >= $o), pv = " ", hv = !1;
  function gv(e, t) {
    switch (e) {
      case "keyup":
        return LC.indexOf(t.keyCode) !== -1;
      case "keydown":
        return t.keyCode !== 229;
      case "keypress":
      case "mousedown":
      case "focusout":
        return !0;
      default:
        return !1;
    }
  }
  function yv(e) {
    return e = e.detail, typeof e == "object" && "data" in e ? e.data : null;
  }
  var qa = !1;
  function BC(e, t) {
    switch (e) {
      case "compositionend":
        return yv(t);
      case "keypress":
        return t.which !== 32 ? null : (hv = !0, pv);
      case "textInput":
        return e = t.data, e === pv && hv ? null : e;
      default:
        return null;
    }
  }
  function kC(e, t) {
    if (qa)
      return e === "compositionend" || !Yu && gv(e, t) ? (e = uv(), vi = ku = vl = null, qa = !1, e) : null;
    switch (e) {
      case "paste":
        return null;
      case "keypress":
        if (!(t.ctrlKey || t.altKey || t.metaKey) || t.ctrlKey && t.altKey) {
          if (t.char && 1 < t.char.length)
            return t.char;
          if (t.which) return String.fromCharCode(t.which);
        }
        return null;
      case "compositionend":
        return vv && t.locale !== "ko" ? null : t.data;
      default:
        return null;
    }
  }
  var PC = {
    color: !0,
    date: !0,
    datetime: !0,
    "datetime-local": !0,
    email: !0,
    month: !0,
    number: !0,
    password: !0,
    range: !0,
    search: !0,
    tel: !0,
    text: !0,
    time: !0,
    url: !0,
    week: !0
  };
  function bv(e) {
    var t = e && e.nodeName && e.nodeName.toLowerCase();
    return t === "input" ? !!PC[e.type] : t === "textarea";
  }
  function Sv(e, t, n, l) {
    Va ? Ya ? Ya.push(l) : Ya = [l] : Va = l, t = bc(t, "onChange"), 0 < t.length && (n = new gi(
      "onChange",
      "change",
      null,
      n,
      l
    ), e.push({ event: n, listeners: t }));
  }
  var Jo = null, Wo = null;
  function GC(e) {
    ig(e, 0);
  }
  function bi(e) {
    var t = Xo(e);
    if (tv(t)) return e;
  }
  function Ev(e, t) {
    if (e === "change") return t;
  }
  var Cv = !1;
  if (Vn) {
    var qu;
    if (Vn) {
      var Xu = "oninput" in document;
      if (!Xu) {
        var xv = document.createElement("div");
        xv.setAttribute("oninput", "return;"), Xu = typeof xv.oninput == "function";
      }
      qu = Xu;
    } else qu = !1;
    Cv = qu && (!document.documentMode || 9 < document.documentMode);
  }
  function wv() {
    Jo && (Jo.detachEvent("onpropertychange", Tv), Wo = Jo = null);
  }
  function Tv(e) {
    if (e.propertyName === "value" && bi(Wo)) {
      var t = [];
      Sv(
        t,
        Wo,
        e,
        Lu(e)
      ), cv(GC, t);
    }
  }
  function IC(e, t, n) {
    e === "focusin" ? (wv(), Jo = t, Wo = n, Jo.attachEvent("onpropertychange", Tv)) : e === "focusout" && wv();
  }
  function VC(e) {
    if (e === "selectionchange" || e === "keyup" || e === "keydown")
      return bi(Wo);
  }
  function YC(e, t) {
    if (e === "click") return bi(t);
  }
  function qC(e, t) {
    if (e === "input" || e === "change")
      return bi(t);
  }
  function XC(e, t) {
    return e === t && (e !== 0 || 1 / e === 1 / t) || e !== e && t !== t;
  }
  var Xt = typeof Object.is == "function" ? Object.is : XC;
  function er(e, t) {
    if (Xt(e, t)) return !0;
    if (typeof e != "object" || e === null || typeof t != "object" || t === null)
      return !1;
    var n = Object.keys(e), l = Object.keys(t);
    if (n.length !== l.length) return !1;
    for (l = 0; l < n.length; l++) {
      var r = n[l];
      if (!Tu.call(t, r) || !Xt(e[r], t[r]))
        return !1;
    }
    return !0;
  }
  function Ku(e) {
    if (e = e || (typeof document < "u" ? document : void 0), typeof e > "u") return null;
    try {
      return e.activeElement || e.body;
    } catch {
      return e.body;
    }
  }
  function _v(e) {
    for (; e && e.firstChild; ) e = e.firstChild;
    return e;
  }
  function Ov(e, t) {
    var n = _v(e);
    e = 0;
    for (var l; n; ) {
      if (n.nodeType === 3) {
        if (l = e + n.textContent.length, e <= t && l >= t)
          return { node: n, offset: t - e };
        e = l;
      }
      e: {
        for (; n; ) {
          if (n.nextSibling) {
            n = n.nextSibling;
            break e;
          }
          n = n.parentNode;
        }
        n = void 0;
      }
      n = _v(n);
    }
  }
  function Rv(e, t) {
    return e && t ? e === t ? !0 : e && e.nodeType === 3 ? !1 : t && t.nodeType === 3 ? Rv(e, t.parentNode) : "contains" in e ? e.contains(t) : e.compareDocumentPosition ? !!(e.compareDocumentPosition(t) & 16) : !1 : !1;
  }
  function Av(e) {
    e = e != null && e.ownerDocument != null && e.ownerDocument.defaultView != null ? e.ownerDocument.defaultView : window;
    for (var t = Ku(e.document); t instanceof e.HTMLIFrameElement; ) {
      try {
        var n = typeof t.contentWindow.location.href == "string";
      } catch {
        n = !1;
      }
      if (n) e = t.contentWindow;
      else break;
      t = Ku(e.document);
    }
    return t;
  }
  function Qu(e) {
    var t = e && e.nodeName && e.nodeName.toLowerCase();
    return t && (t === "input" && (e.type === "text" || e.type === "search" || e.type === "tel" || e.type === "url" || e.type === "password") || t === "textarea" || e.contentEditable === "true");
  }
  var KC = Vn && "documentMode" in document && 11 >= document.documentMode, Xa = null, Zu = null, tr = null, Fu = !1;
  function Nv(e, t, n) {
    var l = n.window === n ? n.document : n.nodeType === 9 ? n : n.ownerDocument;
    Fu || Xa == null || Xa !== Ku(l) || (l = Xa, "selectionStart" in l && Qu(l) ? l = { start: l.selectionStart, end: l.selectionEnd } : (l = (l.ownerDocument && l.ownerDocument.defaultView || window).getSelection(), l = {
      anchorNode: l.anchorNode,
      anchorOffset: l.anchorOffset,
      focusNode: l.focusNode,
      focusOffset: l.focusOffset
    }), tr && er(tr, l) || (tr = l, l = bc(Zu, "onSelect"), 0 < l.length && (t = new gi(
      "onSelect",
      "select",
      null,
      t,
      n
    ), e.push({ event: t, listeners: l }), t.target = Xa)));
  }
  function oa(e, t) {
    var n = {};
    return n[e.toLowerCase()] = t.toLowerCase(), n["Webkit" + e] = "webkit" + t, n["Moz" + e] = "moz" + t, n;
  }
  var Ka = {
    animationend: oa("Animation", "AnimationEnd"),
    animationiteration: oa("Animation", "AnimationIteration"),
    animationstart: oa("Animation", "AnimationStart"),
    transitionrun: oa("Transition", "TransitionRun"),
    transitionstart: oa("Transition", "TransitionStart"),
    transitioncancel: oa("Transition", "TransitionCancel"),
    transitionend: oa("Transition", "TransitionEnd")
  }, $u = {}, Mv = {};
  Vn && (Mv = document.createElement("div").style, "AnimationEvent" in window || (delete Ka.animationend.animation, delete Ka.animationiteration.animation, delete Ka.animationstart.animation), "TransitionEvent" in window || delete Ka.transitionend.transition);
  function ra(e) {
    if ($u[e]) return $u[e];
    if (!Ka[e]) return e;
    var t = Ka[e], n;
    for (n in t)
      if (t.hasOwnProperty(n) && n in Mv)
        return $u[e] = t[n];
    return e;
  }
  var Dv = ra("animationend"), zv = ra("animationiteration"), Uv = ra("animationstart"), QC = ra("transitionrun"), ZC = ra("transitionstart"), FC = ra("transitioncancel"), jv = ra("transitionend"), Lv = /* @__PURE__ */ new Map(), Ju = "abort auxClick beforeToggle cancel canPlay canPlayThrough click close contextMenu copy cut drag dragEnd dragEnter dragExit dragLeave dragOver dragStart drop durationChange emptied encrypted ended error fullscreenChange fullscreenError gotPointerCapture input invalid keyDown keyPress keyUp load loadedData loadedMetadata loadStart lostPointerCapture mouseDown mouseMove mouseOut mouseOver mouseUp paste pause play playing pointerCancel pointerDown pointerMove pointerOut pointerOver pointerUp progress rateChange reset resize seeked seeking stalled submit suspend timeUpdate touchCancel touchEnd touchStart volumeChange scroll toggle touchMove waiting wheel".split(
    " "
  );
  Ju.push("scrollEnd");
  function mn(e, t) {
    Lv.set(e, t), aa(t, [e]);
  }
  var $C = 0;
  function Yn(e, t) {
    if (e.name != null && e.name !== "auto") return e.name;
    if (t.autoName !== null) return t.autoName;
    e = gn.identifierPrefix;
    var n = $C++;
    return e = "_" + e + "t_" + n.toString(32) + "_", t.autoName = e;
  }
  function Hv(e) {
    if (e == null || typeof e == "string")
      return e;
    var t = null, n = vo;
    if (n !== null)
      for (var l = 0; l < n.length; l++) {
        var r = e[n[l]];
        if (r != null) {
          if (r === "none") return "none";
          t = t == null ? r : t + (" " + r);
        }
      }
    return t ?? e.default;
  }
  function qn(e, t) {
    return e = Hv(e), t = Hv(t), t == null ? e === "auto" ? null : e : t === "auto" ? null : t;
  }
  var Si = typeof reportError == "function" ? reportError : function(e) {
    if (typeof window == "object" && typeof window.ErrorEvent == "function") {
      var t = new window.ErrorEvent("error", {
        bubbles: !0,
        cancelable: !0,
        message: typeof e == "object" && e !== null && typeof e.message == "string" ? String(e.message) : String(e),
        error: e
      });
      if (!window.dispatchEvent(t)) return;
    } else if (typeof process == "object" && typeof process.emit == "function") {
      process.emit("uncaughtException", e);
      return;
    }
    console.error(e);
  }, nn = [], Qa = 0, Wu = 0;
  function Ei() {
    for (var e = Qa, t = Wu = Qa = 0; t < e; ) {
      var n = nn[t];
      nn[t++] = null;
      var l = nn[t];
      nn[t++] = null;
      var r = nn[t];
      nn[t++] = null;
      var u = nn[t];
      if (nn[t++] = null, l !== null && r !== null) {
        var p = l.pending;
        p === null ? r.next = r : (r.next = p.next, p.next = r), l.pending = r;
      }
      u !== 0 && Bv(n, r, u);
    }
  }
  function Ci(e, t, n, l) {
    nn[Qa++] = e, nn[Qa++] = t, nn[Qa++] = n, nn[Qa++] = l, Wu |= l, e.lanes |= l, e = e.alternate, e !== null && (e.lanes |= l);
  }
  function es(e, t, n, l) {
    return Ci(e, t, n, l), xi(e);
  }
  function ia(e, t) {
    return Ci(e, null, null, t), xi(e);
  }
  function Bv(e, t, n) {
    e.lanes |= n;
    var l = e.alternate;
    l !== null && (l.lanes |= n);
    for (var r = !1, u = e.return; u !== null; )
      u.childLanes |= n, l = u.alternate, l !== null && (l.childLanes |= n), u.tag === 22 && (e = u.stateNode, e === null || e._visibility & 1 || (r = !0)), e = u, u = u.return;
    return e.tag === 3 ? (u = e.stateNode, r && t !== null && (r = 31 - Yt(n), e = u.hiddenUpdates, l = e[r], l === null ? e[r] = [t] : l.push(t), t.lane = n | 536870912), u) : null;
  }
  function xi(e) {
    if (50 < xr)
      throw xr = 0, dc = null, Error(c(185));
    for (var t = e.return; t !== null; )
      e = t, t = e.return;
    return e.tag === 3 ? e.stateNode : null;
  }
  var Za = {};
  function JC(e, t, n, l) {
    this.tag = e, this.key = n, this.sibling = this.child = this.return = this.stateNode = this.type = this.elementType = null, this.index = 0, this.refCleanup = this.ref = null, this.pendingProps = t, this.dependencies = this.memoizedState = this.updateQueue = this.memoizedProps = null, this.mode = l, this.subtreeFlags = this.flags = 0, this.deletions = null, this.childLanes = this.lanes = 0, this.alternate = null;
  }
  function jt(e, t, n, l) {
    return new JC(e, t, n, l);
  }
  function ts(e) {
    return e = e.prototype, !(!e || !e.isReactComponent);
  }
  function Xn(e, t) {
    var n = e.alternate;
    return n === null ? (n = jt(
      e.tag,
      t,
      e.key,
      e.mode
    ), n.elementType = e.elementType, n.type = e.type, n.stateNode = e.stateNode, n.alternate = e, e.alternate = n) : (n.pendingProps = t, n.type = e.type, n.flags = 0, n.subtreeFlags = 0, n.deletions = null), n.flags = e.flags & 1206910976, n.childLanes = e.childLanes, n.lanes = e.lanes, n.child = e.child, n.memoizedProps = e.memoizedProps, n.memoizedState = e.memoizedState, n.updateQueue = e.updateQueue, t = e.dependencies, n.dependencies = t === null ? null : { lanes: t.lanes, firstContext: t.firstContext }, n.sibling = e.sibling, n.index = e.index, n.ref = e.ref, n.refCleanup = e.refCleanup, n;
  }
  function kv(e, t) {
    e.flags &= 1206910978;
    var n = e.alternate;
    return n === null ? (e.childLanes = 0, e.lanes = t, e.child = null, e.subtreeFlags = 0, e.memoizedProps = null, e.memoizedState = null, e.updateQueue = null, e.dependencies = null, e.stateNode = null) : (e.childLanes = n.childLanes, e.lanes = n.lanes, e.child = n.child, e.subtreeFlags = 0, e.deletions = null, e.memoizedProps = n.memoizedProps, e.memoizedState = n.memoizedState, e.updateQueue = n.updateQueue, e.type = n.type, t = n.dependencies, e.dependencies = t === null ? null : {
      lanes: t.lanes,
      firstContext: t.firstContext
    }), e;
  }
  function wi(e, t, n, l, r, u) {
    var p = 0;
    if (l = e, typeof l == "function") ts(l) && (p = 1);
    else if (typeof l == "string")
      p = _x(
        e,
        n,
        En.current
      ) ? 26 : e === "html" || e === "head" || e === "body" ? 27 : 5;
    else
      e: switch (l) {
        case ge:
          return e = jt(31, n, t, r), e.elementType = ge, e.lanes = u, e;
        case J:
          return ca(n.children, r, u, t);
        case W:
          p = 8, r |= 24;
          break;
        case oe:
          return e = jt(12, n, t, r | 2), e.elementType = oe, e.lanes = u, e;
        case ee:
          return e = jt(13, n, t, r), e.elementType = ee, e.lanes = u, e;
        case F:
          return e = jt(19, n, t, r), e.elementType = F, e.lanes = u, e;
        case we:
        case M:
          return e = r | 32, e = jt(30, n, t, e), e.elementType = M, e.lanes = u, e.stateNode = {
            autoName: null,
            paired: null,
            clones: null,
            ref: null
          }, e;
        default:
          if (typeof l == "object" && l !== null)
            switch (l.$$typeof) {
              case ae:
                p = 10;
                break e;
              case re:
                p = 9;
                break e;
              case L:
                p = 11;
                break e;
              case $:
                p = 14;
                break e;
              case Y:
                p = 16, l = null;
                break e;
            }
          p = 29, n = Error(
            c(130, e === null ? "null" : typeof e, "")
          ), l = null;
      }
    return t = jt(p, n, t, r), t.elementType = e, t.type = l, t.lanes = u, t;
  }
  function ca(e, t, n, l) {
    return e = jt(7, e, l, t), e.lanes = n, e;
  }
  function ns(e, t, n) {
    return e = jt(6, e, null, t), e.lanes = n, e;
  }
  function Pv(e) {
    var t = jt(18, null, null, 0);
    return t.stateNode = e, t;
  }
  function ls(e, t, n) {
    return t = jt(
      4,
      e.children !== null ? e.children : [],
      e.key,
      t
    ), t.lanes = n, t.stateNode = {
      containerInfo: e.containerInfo,
      pendingChildren: null,
      implementation: e.implementation
    }, t;
  }
  var Gv = /* @__PURE__ */ new WeakMap();
  function ln(e, t) {
    if (typeof e == "object" && e !== null) {
      var n = Gv.get(e);
      return n !== void 0 ? n : (t = {
        value: e,
        source: t,
        stack: jm(t)
      }, Gv.set(e, t), t);
    }
    return {
      value: e,
      source: t,
      stack: jm(t)
    };
  }
  var Fa = [], $a = 0, Ti = null, nr = 0, an = [], on = 0, hl = null, xn = 1, wn = "";
  function Kn(e, t) {
    Fa[$a++] = nr, Fa[$a++] = Ti, Ti = e, nr = t;
  }
  function Iv(e, t, n) {
    an[on++] = xn, an[on++] = wn, an[on++] = hl, hl = e;
    var l = xn;
    e = wn;
    var r = 32 - Yt(l) - 1;
    l &= ~(1 << r), n += 1;
    var u = 32 - Yt(t) + r;
    if (30 < u) {
      var p = r - r % 5;
      u = (l & (1 << p) - 1).toString(32), l >>= p, r -= p, xn = 1 << 32 - Yt(t) + r | n << r | l, wn = u + e;
    } else
      xn = 1 << u | n << r | l, wn = e;
  }
  function _i(e) {
    e.return !== null && (Kn(e, 1), Iv(e, 1, 0));
  }
  function as(e) {
    for (; e === Ti; )
      Ti = Fa[--$a], Fa[$a] = null, nr = Fa[--$a], Fa[$a] = null;
    for (; e === hl; )
      hl = an[--on], an[on] = null, wn = an[--on], an[on] = null, xn = an[--on], an[on] = null;
  }
  function Vv(e, t) {
    an[on++] = xn, an[on++] = wn, an[on++] = hl, xn = t.id, wn = t.overflow, hl = e;
  }
  var vt = null, Ke = null, Te = !1, gl = null, rn = !1, os = Error(c(519));
  function yl(e) {
    var t = Error(
      c(
        418,
        1 < arguments.length && arguments[1] !== void 0 && arguments[1] ? "text" : "HTML",
        ""
      )
    );
    throw lr(ln(t, e)), os;
  }
  function Yv(e) {
    var t = e.stateNode, n = e.type, l = e.memoizedProps;
    switch (t[yt] = e, t[Ut] = l, n) {
      case "dialog":
        Re("cancel", t), Re("close", t);
        break;
      case "iframe":
      case "object":
      case "embed":
        Re("load", t);
        break;
      case "video":
      case "audio":
        for (n = 0; n < Tr.length; n++)
          Re(Tr[n], t);
        break;
      case "source":
        Re("error", t);
        break;
      case "img":
      case "image":
      case "link":
        Re("error", t), Re("load", t);
        break;
      case "details":
        Re("toggle", t);
        break;
      case "input":
        Re("invalid", t), nv(
          t,
          l.value,
          l.defaultValue,
          l.checked,
          l.defaultChecked,
          l.type,
          l.name,
          !0
        );
        break;
      case "select":
        Re("invalid", t);
        break;
      case "textarea":
        Re("invalid", t), av(t, l.value, l.defaultValue, l.children);
    }
    n = l.children, typeof n != "string" && typeof n != "number" && typeof n != "bigint" || t.textContent === "" + n || l.suppressHydrationWarning === !0 || fg(t.textContent, n) ? (l.popover != null && (Re("beforetoggle", t), Re("toggle", t)), l.onScroll != null && Re("scroll", t), l.onScrollEnd != null && Re("scrollend", t), l.onClick != null && (t.onclick = Cn), t = !0) : t = !1, t || yl(e, !0);
  }
  function Oi(e) {
    for (vt = e.return; vt; )
      switch (vt.tag) {
        case 5:
        case 31:
        case 13:
          rn = !1;
          return;
        case 27:
        case 3:
          rn = !0;
          return;
        default:
          vt = vt.return;
      }
  }
  function Ja(e) {
    if (e !== vt) return !1;
    if (!Te) return Oi(e), Te = !0, !1;
    var t = e.tag, n;
    if ((n = t !== 3 && t !== 27) && ((n = t === 5) && (n = e.type, n = !(n !== "form" && n !== "button") || Lf(e.type, e.memoizedProps)), n = !n), n && Ke && yl(e), Oi(e), t === 13) {
      if (e = e.memoizedState, e = e !== null ? e.dehydrated : null, !e) throw Error(c(317));
      Ke = Ng(e);
    } else if (t === 31) {
      if (e = e.memoizedState, e = e !== null ? e.dehydrated : null, !e) throw Error(c(317));
      Ke = Ng(e);
    } else
      t === 27 ? (t = Ke, Ul(e.type) ? (e = qf, qf = null, Ke = e) : Ke = t) : Ke = vt ? un(e.stateNode.nextSibling) : null;
    return !0;
  }
  function ua() {
    Ke = vt = null, Te = !1;
  }
  function rs() {
    var e = gl;
    return e !== null && (Bt === null ? Bt = e : Bt.push.apply(
      Bt,
      e
    ), gl = null), e;
  }
  function lr(e) {
    gl === null ? gl = [e] : gl.push(e);
  }
  var is = zt(null), sa = null, Qn = null;
  function bl(e, t, n) {
    Be(is, t._currentValue), t._currentValue = n;
  }
  function Zn(e) {
    e._currentValue = is.current, tt(is);
  }
  function Ri(e, t, n) {
    for (; e !== null; ) {
      var l = e.alternate;
      if ((e.childLanes & t) !== t ? (e.childLanes |= t, l !== null && (l.childLanes |= t)) : l !== null && (l.childLanes & t) !== t && (l.childLanes |= t), e === n) break;
      e = e.return;
    }
  }
  function cs(e, t, n, l) {
    var r = e.child;
    for (r !== null && (r.return = e); r !== null; ) {
      var u = r.dependencies;
      if (u !== null) {
        var p = r.child;
        u = u.firstContext;
        e: for (; u !== null; ) {
          var S = u;
          u = r;
          for (var O = 0; O < t.length; O++)
            if (S.context === t[O]) {
              u.lanes |= n, S = u.alternate, S !== null && (S.lanes |= n), Ri(
                u.return,
                n,
                e
              ), l || (p = null);
              break e;
            }
          u = S.next;
        }
      } else if (r.tag === 18) {
        if (p = r.return, p === null) throw Error(c(341));
        p.lanes |= n, u = p.alternate, u !== null && (u.lanes |= n), Ri(p, n, e), p = null;
      } else
        r.tag === 13 && r.memoizedState !== null && r.memoizedState.dehydrated === null ? (r.lanes |= n, p = r.alternate, p !== null && (p.lanes |= n), Ri(
          r.return,
          n,
          e
        ), p = r.child, p = p !== null ? p.sibling : null) : p = r.child;
      if (p !== null) p.return = r;
      else
        for (p = r; p !== null; ) {
          if (p === e) {
            p = null;
            break;
          }
          if (r = p.sibling, r !== null) {
            r.return = p.return, p = r;
            break;
          }
          p = p.return;
        }
      r = p;
    }
  }
  function fa(e, t, n, l) {
    e = null;
    for (var r = t, u = !1; r !== null; ) {
      if (!u) {
        if ((r.flags & 524288) !== 0) u = !0;
        else if ((r.flags & 262144) !== 0) break;
      }
      if (r.tag === 10) {
        var p = r.alternate;
        if (p === null) throw Error(c(387));
        if (p = p.memoizedProps, p !== null) {
          var S = r.type;
          Xt(r.pendingProps.value, p.value) || (e !== null ? e.push(S) : e = [S]);
        }
      } else if (r === ti.current) {
        if (p = r.alternate, p === null) throw Error(c(387));
        p.memoizedState.memoizedState !== r.memoizedState.memoizedState && (e !== null ? e.push(wo) : e = [wo]);
      }
      r = r.return;
    }
    return e !== null && cs(
      t,
      e,
      n,
      l
    ), t.flags |= 262144, e !== null;
  }
  function Ai(e) {
    for (e = e.firstContext; e !== null; ) {
      if (!Xt(
        e.context._currentValue,
        e.memoizedValue
      ))
        return !0;
      e = e.next;
    }
    return !1;
  }
  function da(e) {
    sa = e, Qn = null, e = e.dependencies, e !== null && (e.firstContext = null);
  }
  function bt(e) {
    return qv(sa, e);
  }
  function Ni(e, t) {
    return sa === null && da(e), qv(e, t);
  }
  function qv(e, t) {
    var n = t._currentValue;
    if (t = { context: t, memoizedValue: n, next: null }, Qn === null) {
      if (e === null) throw Error(c(308));
      Qn = t, e.dependencies = { lanes: 0, firstContext: t }, e.flags |= 524288;
    } else Qn = Qn.next = t;
    return n;
  }
  var WC = typeof AbortController < "u" ? AbortController : function() {
    var e = [], t = this.signal = {
      aborted: !1,
      addEventListener: function(n, l) {
        e.push(l);
      }
    };
    this.abort = function() {
      t.aborted = !0, e.forEach(function(n) {
        return n();
      });
    };
  }, e1 = a.unstable_scheduleCallback, t1 = a.unstable_NormalPriority, lt = {
    $$typeof: ae,
    Consumer: null,
    Provider: null,
    _currentValue: null,
    _currentValue2: null,
    _threadCount: 0
  };
  function us() {
    return {
      controller: new WC(),
      data: /* @__PURE__ */ new Map(),
      refCount: 0
    };
  }
  function ar(e) {
    e.refCount--, e.refCount === 0 && e1(t1, function() {
      e.controller.abort();
    });
  }
  function Xv(e, t) {
    if ((e.pendingLanes & 4194048) !== 0) {
      var n = e.transitionTypes;
      for (n === null && (n = e.transitionTypes = []), e = 0; e < t.length; e++) {
        var l = t[e];
        n.indexOf(l) === -1 && n.push(l);
      }
    }
  }
  var or = null;
  function n1(e) {
    var t = e.transitionTypes;
    return e.transitionTypes = null, t;
  }
  var rr = null, ss = 0, ma = 0, Wa = null;
  function l1(e, t) {
    if (rr === null) {
      var n = rr = [];
      ss = 0, ma = Of(), Wa = {
        status: "pending",
        value: void 0,
        then: function(l) {
          n.push(l);
        }
      };
    }
    return ss++, t.then(Kv, Kv), t;
  }
  function Kv() {
    if (--ss === 0 && (or = null, rr !== null)) {
      Wa !== null && (Wa.status = "fulfilled");
      var e = rr;
      rr = null, ma = 0, Wa = null;
      for (var t = 0; t < e.length; t++) (0, e[t])();
    }
  }
  function a1(e, t) {
    var n = [], l = {
      status: "pending",
      value: null,
      reason: null,
      then: function(r) {
        n.push(r);
      }
    };
    return e.then(
      function() {
        l.status = "fulfilled", l.value = t;
        for (var r = 0; r < n.length; r++) (0, n[r])(t);
      },
      function(r) {
        for (l.status = "rejected", l.reason = r, r = 0; r < n.length; r++)
          (0, n[r])(void 0);
      }
    ), l;
  }
  var Qv = ie.S;
  ie.S = function(e, t) {
    if (Ph = It(), typeof t == "object" && t !== null && typeof t.then == "function" && l1(e, t), or !== null)
      for (var n = yo; n !== null; )
        Xv(n, or), n = n.next;
    if (n = e.types, n !== null) {
      for (var l = yo; l !== null; )
        Xv(l, n), l = l.next;
      if (ma !== 0) {
        l = or, l === null && (l = or = []);
        for (var r = 0; r < n.length; r++) {
          var u = n[r];
          l.indexOf(u) === -1 && l.push(u);
        }
      }
    }
    Qv !== null && Qv(e, t);
  };
  var va = zt(null);
  function fs() {
    var e = va.current;
    return e !== null ? e : Xe.pooledCache;
  }
  function Mi(e, t) {
    t === null ? Be(va, va.current) : Be(va, t.pool);
  }
  function Zv() {
    var e = fs();
    return e === null ? null : { parent: lt._currentValue, pool: e };
  }
  var eo = Error(c(460)), ds = Error(c(474)), Di = Error(c(542)), zi = { then: function() {
  } };
  function Fv(e) {
    return e = e.status, e === "fulfilled" || e === "rejected";
  }
  function $v(e, t, n) {
    switch (n = e[n], n === void 0 ? e.push(t) : n !== t && (t.then(Cn, Cn), t = n), t.status) {
      case "fulfilled":
        return t.value;
      case "rejected":
        throw e = t.reason, Wv(e), e === void 0 && !("reason" in t) ? Error(c(600)) : e;
      default:
        if (typeof t.status == "string") t.then(Cn, Cn);
        else {
          if (e = Xe, e !== null && 100 < e.shellSuspendCounter)
            throw Error(c(482));
          e = t, e.status = "pending", e.then(
            function(l) {
              if (t.status === "pending") {
                var r = t;
                r.status = "fulfilled", r.value = l;
              }
            },
            function(l) {
              if (t.status === "pending") {
                var r = t;
                r.status = "rejected", r.reason = l;
              }
            }
          );
        }
        switch (t.status) {
          case "fulfilled":
            return t.value;
          case "rejected":
            throw e = t.reason, Wv(e), e;
        }
        throw ha = t, eo;
    }
  }
  function pa(e) {
    try {
      var t = e._init;
      return t(e._payload);
    } catch (n) {
      throw n !== null && typeof n == "object" && typeof n.then == "function" ? (ha = n, eo) : n;
    }
  }
  var ha = null;
  function Jv() {
    if (ha === null) throw Error(c(459));
    var e = ha;
    return ha = null, e;
  }
  function Wv(e) {
    if (e === eo || e === Di)
      throw Error(c(483));
  }
  var to = null, ir = 0;
  function Ui(e) {
    var t = ir;
    return ir += 1, to === null && (to = []), $v(to, e, t);
  }
  function Sl(e, t) {
    t = t.props.ref, e.ref = t !== void 0 ? t : null;
  }
  function ji(e, t) {
    throw t.$$typeof === z ? Error(c(525)) : (e = Object.prototype.toString.call(t), Error(
      c(
        31,
        e === "[object Object]" ? "object with keys {" + Object.keys(t).join(", ") + "}" : e
      )
    ));
  }
  function ep(e) {
    function t(H, D) {
      if (e) {
        var G = H.deletions;
        G === null ? (H.deletions = [D], H.flags |= 16) : G.push(D);
      }
    }
    function n(H, D) {
      if (!e) return null;
      for (; D !== null; )
        t(H, D), D = D.sibling;
      return null;
    }
    function l(H) {
      for (var D = /* @__PURE__ */ new Map(); H !== null; )
        H.key === null ? D.set(H.index, H) : D.set(H.key, H), H = H.sibling;
      return D;
    }
    function r(H, D) {
      return H = Xn(H, D), H.index = 0, H.sibling = null, H;
    }
    function u(H, D, G) {
      return H.index = G, e ? (G = H.alternate, G !== null ? (G = G.index, G < D ? (H.flags |= 2, D) : G) : (H.flags |= 134217730, D)) : (H.flags |= 1048576, D);
    }
    function p(H) {
      return e && H.alternate === null && (H.flags |= 134217730), H;
    }
    function S(H, D, G, K) {
      return D === null || D.tag !== 6 ? (D = ns(G, H.mode, K), D.return = H, D) : (D = r(D, G), D.return = H, D);
    }
    function O(H, D, G, K) {
      var fe = G.type;
      return fe === J ? (H = V(
        H,
        D,
        G.props.children,
        K,
        G.key
      ), Sl(H, G), H) : D !== null && (D.elementType === fe || typeof fe == "object" && fe !== null && fe.$$typeof === Y && pa(fe) === D.type) ? (D = r(D, G.props), Sl(D, G), D.return = H, D) : (D = wi(
        G.type,
        G.key,
        G.props,
        null,
        H.mode,
        K
      ), Sl(D, G), D.return = H, D);
    }
    function k(H, D, G, K) {
      return D === null || D.tag !== 4 || D.stateNode.containerInfo !== G.containerInfo || D.stateNode.implementation !== G.implementation ? (D = ls(G, H.mode, K), D.return = H, D) : (D = r(D, G.children || []), D.return = H, D);
    }
    function V(H, D, G, K, fe) {
      return D === null || D.tag !== 7 ? (D = ca(
        G,
        H.mode,
        K,
        fe
      ), D.return = H, D) : (D = r(D, G), D.return = H, D);
    }
    function Q(H, D, G) {
      if (typeof D == "string" && D !== "" || typeof D == "number" || typeof D == "bigint")
        return D = ns(
          "" + D,
          H.mode,
          G
        ), D.return = H, D;
      if (typeof D == "object" && D !== null) {
        switch (D.$$typeof) {
          case Z:
            return G = wi(
              D.type,
              D.key,
              D.props,
              null,
              H.mode,
              G
            ), Sl(G, D), G.return = H, G;
          case le:
            return D = ls(
              D,
              H.mode,
              G
            ), D.return = H, D;
          case Y:
            return D = pa(D), Q(H, D, G);
        }
        if (ce(D) || ne(D))
          return D = ca(
            D,
            H.mode,
            G,
            null
          ), D.return = H, D;
        if (typeof D.then == "function")
          return Q(H, Ui(D), G);
        if (D.$$typeof === ae)
          return Q(
            H,
            Ni(H, D),
            G
          );
        ji(H, D);
      }
      return null;
    }
    function j(H, D, G, K) {
      var fe = D !== null ? D.key : null;
      if (typeof G == "string" && G !== "" || typeof G == "number" || typeof G == "bigint")
        return fe !== null ? null : S(H, D, "" + G, K);
      if (typeof G == "object" && G !== null) {
        switch (G.$$typeof) {
          case Z:
            return G.key === fe ? O(H, D, G, K) : null;
          case le:
            return G.key === fe ? k(H, D, G, K) : null;
          case Y:
            return G = pa(G), j(H, D, G, K);
        }
        if (ce(G) || ne(G))
          return fe !== null ? null : V(H, D, G, K, null);
        if (typeof G.then == "function")
          return j(
            H,
            D,
            Ui(G),
            K
          );
        if (G.$$typeof === ae)
          return j(
            H,
            D,
            Ni(H, G),
            K
          );
        ji(H, G);
      }
      return null;
    }
    function I(H, D, G, K, fe) {
      if (typeof K == "string" && K !== "" || typeof K == "number" || typeof K == "bigint")
        return H = H.get(G) || null, S(D, H, "" + K, fe);
      if (typeof K == "object" && K !== null) {
        switch (K.$$typeof) {
          case Z:
            return H = H.get(
              K.key === null ? G : K.key
            ) || null, O(D, H, K, fe);
          case le:
            return H = H.get(
              K.key === null ? G : K.key
            ) || null, k(D, H, K, fe);
          case Y:
            return K = pa(K), I(
              H,
              D,
              G,
              K,
              fe
            );
        }
        if (ce(K) || ne(K))
          return H = H.get(G) || null, V(D, H, K, fe, null);
        if (typeof K.then == "function")
          return I(
            H,
            D,
            G,
            Ui(K),
            fe
          );
        if (K.$$typeof === ae)
          return I(
            H,
            D,
            G,
            Ni(D, K),
            fe
          );
        ji(D, K);
      }
      return null;
    }
    function ue(H, D, G, K) {
      for (var fe = null, Me = null, he = D, Se = D = 0, rt = null; he !== null && Se < G.length; Se++) {
        he.index > Se ? (rt = he, he = null) : rt = he.sibling;
        var De = j(
          H,
          he,
          G[Se],
          K
        );
        if (De === null) {
          he === null && (he = rt);
          break;
        }
        e && he && De.alternate === null && t(H, he), D = u(De, D, Se), Me === null ? fe = De : Me.sibling = De, Me = De, he = rt;
      }
      if (Se === G.length)
        return n(H, he), Te && Kn(H, Se), fe;
      if (he === null) {
        for (; Se < G.length; Se++)
          he = Q(H, G[Se], K), he !== null && (D = u(
            he,
            D,
            Se
          ), Me === null ? fe = he : Me.sibling = he, Me = he);
        return Te && Kn(H, Se), fe;
      }
      for (he = l(he); Se < G.length; Se++)
        rt = I(
          he,
          H,
          Se,
          G[Se],
          K
        ), rt !== null && (e && (De = rt.alternate, De !== null && he.delete(De.key === null ? Se : De.key)), D = u(
          rt,
          D,
          Se
        ), Me === null ? fe = rt : Me.sibling = rt, Me = rt);
      return e && he.forEach(function(kl) {
        return t(H, kl);
      }), Te && Kn(H, Se), fe;
    }
    function pe(H, D, G, K) {
      if (G == null) throw Error(c(151));
      for (var fe = null, Me = null, he = D, Se = D = 0, rt = null, De = G.next(); he !== null && !De.done; Se++, De = G.next()) {
        he.index > Se ? (rt = he, he = null) : rt = he.sibling;
        var kl = j(H, he, De.value, K);
        if (kl === null) {
          he === null && (he = rt);
          break;
        }
        e && he && kl.alternate === null && t(H, he), D = u(kl, D, Se), Me === null ? fe = kl : Me.sibling = kl, Me = kl, he = rt;
      }
      if (De.done)
        return n(H, he), Te && Kn(H, Se), fe;
      if (he === null) {
        for (; !De.done; Se++, De = G.next())
          De = Q(H, De.value, K), De !== null && (D = u(De, D, Se), Me === null ? fe = De : Me.sibling = De, Me = De);
        return Te && Kn(H, Se), fe;
      }
      for (he = l(he); !De.done; Se++, De = G.next())
        De = I(he, H, Se, De.value, K), De !== null && (e && (rt = De.alternate, rt !== null && he.delete(
          rt.key === null ? Se : rt.key
        )), D = u(De, D, Se), Me === null ? fe = De : Me.sibling = De, Me = De);
      return e && he.forEach(function(Bx) {
        return t(H, Bx);
      }), Te && Kn(H, Se), fe;
    }
    function xe(H, D, G, K) {
      if (typeof G == "object" && G !== null && G.type === J && G.key === null && G.props.ref === void 0 && (G = G.props.children), typeof G == "object" && G !== null) {
        switch (G.$$typeof) {
          case Z:
            e: {
              for (var fe = G.key; D !== null; ) {
                if (D.key === fe) {
                  if (fe = G.type, fe === J) {
                    if (D.tag === 7) {
                      n(
                        H,
                        D.sibling
                      ), K = r(
                        D,
                        G.props.children
                      ), Sl(K, G), K.return = H, H = K;
                      break e;
                    }
                  } else if (D.elementType === fe || typeof fe == "object" && fe !== null && fe.$$typeof === Y && pa(fe) === D.type) {
                    n(
                      H,
                      D.sibling
                    ), K = r(D, G.props), Sl(K, G), K.return = H, H = K;
                    break e;
                  }
                  n(H, D);
                  break;
                } else t(H, D);
                D = D.sibling;
              }
              G.type === J ? (K = ca(
                G.props.children,
                H.mode,
                K,
                G.key
              ), Sl(K, G), K.return = H, H = K) : (K = wi(
                G.type,
                G.key,
                G.props,
                null,
                H.mode,
                K
              ), Sl(K, G), K.return = H, H = K);
            }
            return p(H);
          case le:
            e: {
              for (fe = G.key; D !== null; ) {
                if (D.key === fe)
                  if (D.tag === 4 && D.stateNode.containerInfo === G.containerInfo && D.stateNode.implementation === G.implementation) {
                    n(
                      H,
                      D.sibling
                    ), K = r(D, G.children || []), K.return = H, H = K;
                    break e;
                  } else {
                    n(H, D);
                    break;
                  }
                else t(H, D);
                D = D.sibling;
              }
              K = ls(G, H.mode, K), K.return = H, H = K;
            }
            return p(H);
          case Y:
            return G = pa(G), xe(
              H,
              D,
              G,
              K
            );
        }
        if (ce(G))
          return ue(
            H,
            D,
            G,
            K
          );
        if (ne(G)) {
          if (fe = ne(G), typeof fe != "function") throw Error(c(150));
          return G = fe.call(G), pe(
            H,
            D,
            G,
            K
          );
        }
        if (typeof G.then == "function")
          return xe(
            H,
            D,
            Ui(G),
            K
          );
        if (G.$$typeof === ae)
          return xe(
            H,
            D,
            Ni(H, G),
            K
          );
        ji(H, G);
      }
      return typeof G == "string" && G !== "" || typeof G == "number" || typeof G == "bigint" ? (G = "" + G, D !== null && D.tag === 6 ? (n(H, D.sibling), K = r(D, G), K.return = H, H = K) : (n(H, D), K = ns(G, H.mode, K), K.return = H, H = K), p(H)) : n(H, D);
    }
    return function(H, D, G, K) {
      try {
        ir = 0;
        var fe = xe(
          H,
          D,
          G,
          K
        );
        return to = null, fe;
      } catch (he) {
        if (he === eo || he === Di) throw he;
        var Me = jt(29, he, null, H.mode);
        return Me.lanes = K, Me.return = H, Me;
      }
    };
  }
  var ga = ep(!0), tp = ep(!1), El = !1;
  function ms(e) {
    e.updateQueue = {
      baseState: e.memoizedState,
      firstBaseUpdate: null,
      lastBaseUpdate: null,
      shared: { pending: null, lanes: 0, hiddenCallbacks: null },
      callbacks: null
    };
  }
  function vs(e, t) {
    e = e.updateQueue, t.updateQueue === e && (t.updateQueue = {
      baseState: e.baseState,
      firstBaseUpdate: e.firstBaseUpdate,
      lastBaseUpdate: e.lastBaseUpdate,
      shared: e.shared,
      callbacks: null
    });
  }
  function Cl(e) {
    return { lane: e, tag: 0, payload: null, callback: null, next: null };
  }
  function xl(e, t, n) {
    var l = e.updateQueue;
    if (l === null) return null;
    if (l = l.shared, (He & 2) !== 0) {
      var r = l.pending;
      return r === null ? t.next = t : (t.next = r.next, r.next = t), l.pending = t, t = xi(e), Bv(e, null, n), t;
    }
    return Ci(e, l, t, n), xi(e);
  }
  function cr(e, t, n) {
    if (t = t.updateQueue, t !== null && (t = t.shared, (n & 4194048) !== 0)) {
      var l = t.lanes;
      l &= e.pendingLanes, n |= l, t.lanes = n, Im(e, n);
    }
  }
  function ps(e, t) {
    var n = e.updateQueue, l = e.alternate;
    if (l !== null && (l = l.updateQueue, n === l)) {
      var r = null, u = null;
      if (n = n.firstBaseUpdate, n !== null) {
        do {
          var p = {
            lane: n.lane,
            tag: n.tag,
            payload: n.payload,
            callback: null,
            next: null
          };
          u === null ? r = u = p : u = u.next = p, n = n.next;
        } while (n !== null);
        u === null ? r = u = t : u = u.next = t;
      } else r = u = t;
      n = {
        baseState: l.baseState,
        firstBaseUpdate: r,
        lastBaseUpdate: u,
        shared: l.shared,
        callbacks: l.callbacks
      }, e.updateQueue = n;
      return;
    }
    e = n.lastBaseUpdate, e === null ? n.firstBaseUpdate = t : e.next = t, n.lastBaseUpdate = t;
  }
  var hs = !1;
  function ur() {
    if (hs) {
      var e = Wa;
      if (e !== null) throw e;
    }
  }
  function sr(e, t, n, l) {
    hs = !1;
    var r = e.updateQueue;
    El = !1;
    var u = r.firstBaseUpdate, p = r.lastBaseUpdate, S = r.shared.pending;
    if (S !== null) {
      r.shared.pending = null;
      var O = S, k = O.next;
      O.next = null, p === null ? u = k : p.next = k, p = O;
      var V = e.alternate;
      V !== null && (V = V.updateQueue, S = V.lastBaseUpdate, S !== p && (S === null ? V.firstBaseUpdate = k : S.next = k, V.lastBaseUpdate = O));
    }
    if (u !== null) {
      var Q = r.baseState;
      p = 0, V = k = O = null, S = u;
      do {
        var j = S.lane & -536870913, I = j !== S.lane;
        if (I ? (Ne & j) === j : (l & j) === j) {
          j !== 0 && j === ma && (hs = !0), V !== null && (V = V.next = {
            lane: 0,
            tag: S.tag,
            payload: S.payload,
            callback: null,
            next: null
          });
          e: {
            var ue = e, pe = S;
            j = t;
            var xe = n;
            switch (pe.tag) {
              case 1:
                if (ue = pe.payload, typeof ue == "function") {
                  Q = ue.call(xe, Q, j);
                  break e;
                }
                Q = ue;
                break e;
              case 3:
                ue.flags = ue.flags & -65537 | 128;
              case 0:
                if (ue = pe.payload, j = typeof ue == "function" ? ue.call(xe, Q, j) : ue, j == null) break e;
                Q = B({}, Q, j);
                break e;
              case 2:
                El = !0;
            }
          }
          j = S.callback, j !== null && (e.flags |= 64, I && (e.flags |= 8192), I = r.callbacks, I === null ? r.callbacks = [j] : I.push(j));
        } else
          I = {
            lane: j,
            tag: S.tag,
            payload: S.payload,
            callback: S.callback,
            next: null
          }, V === null ? (k = V = I, O = Q) : V = V.next = I, p |= j;
        if (S = S.next, S === null) {
          if (S = r.shared.pending, S === null)
            break;
          I = S, S = I.next, I.next = null, r.lastBaseUpdate = I, r.shared.pending = null;
        }
      } while (!0);
      V === null && (O = Q), r.baseState = O, r.firstBaseUpdate = k, r.lastBaseUpdate = V, u === null && (r.shared.lanes = 0), Nl |= p, e.lanes = p, e.memoizedState = Q;
    }
  }
  function np(e, t) {
    if (typeof e != "function")
      throw Error(c(191, e));
    e.call(t);
  }
  function lp(e, t) {
    var n = e.callbacks;
    if (n !== null)
      for (e.callbacks = null, e = 0; e < n.length; e++)
        np(n[e], t);
  }
  var wl = zt(null), Li = zt(0);
  function ap(e, t) {
    e = el, Be(Li, e), Be(wl, t), el = e | t.baseLanes;
  }
  function gs() {
    Be(Li, el), Be(wl, wl.current);
  }
  function ys() {
    el = Li.current, tt(wl), tt(Li);
  }
  var St = zt(null), _t = null;
  function Tl(e) {
    var t = e.alternate;
    Be(Et, Et.current & 1), Be(St, e), _t === null && (t === null || wl.current !== null || t.memoizedState !== null) && (_t = e);
  }
  function bs(e) {
    Be(Et, Et.current), Be(St, e), _t === null && (_t = e);
  }
  function op(e) {
    e.tag === 22 ? (Be(Et, Et.current), Be(St, e), _t === null && (_t = e)) : _l();
  }
  function _l() {
    Be(Et, Et.current), Be(St, St.current);
  }
  function Kt(e) {
    tt(St), _t === e && (_t = null), tt(Et);
  }
  var Et = zt(0);
  function fr(e, t) {
    Be(St, St.current), Be(Et, t);
  }
  function Ss(e) {
    tt(Et), tt(St), _t === e && (_t = null);
  }
  function Hi(e) {
    for (var t = e; t !== null; ) {
      if (t.tag === 13) {
        var n = t.memoizedState;
        if (n !== null && (n = n.dehydrated, n === null || Vf(n) || Yf(n)))
          return t;
      } else if (t.tag === 19 && t.memoizedProps.revealOrder !== "independent") {
        if ((t.flags & 128) !== 0) return t;
      } else if (t.child !== null) {
        t.child.return = t, t = t.child;
        continue;
      }
      if (t === e) break;
      for (; t.sibling === null; ) {
        if (t.return === null || t.return === e) return null;
        t = t.return;
      }
      t.sibling.return = t.return, t = t.sibling;
    }
    return null;
  }
  var Fn = 0, Ce = null, qe = null, at = null, Bi = !1, no = !1, ya = !1, ki = 0, dr = 0, lo = null, o1 = 0;
  function We() {
    throw Error(c(321));
  }
  function Es(e, t) {
    if (t === null) return !1;
    for (var n = 0; n < t.length && n < e.length; n++)
      if (!Xt(e[n], t[n])) return !1;
    return !0;
  }
  function Cs(e, t, n, l, r, u) {
    return Fn = u, Ce = t, t.memoizedState = null, t.updateQueue = null, t.lanes = 0, ie.H = e === null || e.memoizedState === null ? Ip : Vp, ya = !1, u = n(l, r), ya = !1, no && (u = ip(
      t,
      n,
      l,
      r
    )), rp(e), u;
  }
  function rp(e) {
    ie.H = Xi;
    var t = qe !== null && qe.next !== null;
    if (Fn = 0, at = qe = Ce = null, Bi = !1, dr = 0, lo = null, t) throw Error(c(300));
    e === null || ot || (e = e.dependencies, e !== null && Ai(e) && (ot = !0));
  }
  function ip(e, t, n, l) {
    Ce = e;
    var r = 0;
    do {
      if (no && (lo = null), dr = 0, no = !1, 25 <= r) throw Error(c(301));
      if (r += 1, at = qe = null, e.updateQueue != null) {
        var u = e.updateQueue;
        u.lastEffect = null, u.events = null, u.stores = null, u.memoCache != null && (u.memoCache.index = 0);
      }
      ie.H = m1, u = t(n, l);
    } while (no);
    return u;
  }
  function r1() {
    var e = ie.H, t = e.useState()[0];
    return t = typeof t.then == "function" ? mr(t) : t, e = e.useState()[0], (qe !== null ? qe.memoizedState : null) !== e && (Ce.flags |= 1024), t;
  }
  function xs() {
    var e = ki !== 0;
    return ki = 0, e;
  }
  function ws(e, t, n) {
    t.updateQueue = e.updateQueue, t.flags &= -2053, e.lanes &= ~n;
  }
  function Ts(e) {
    if (Bi) {
      for (e = e.memoizedState; e !== null; ) {
        var t = e.queue;
        t !== null && (t.pending = null), e = e.next;
      }
      Bi = !1;
    }
    Fn = 0, at = qe = Ce = null, no = !1, dr = ki = 0, lo = null;
  }
  function Rt() {
    var e = {
      memoizedState: null,
      baseState: null,
      baseQueue: null,
      queue: null,
      next: null
    };
    return at === null ? Ce.memoizedState = at = e : at = at.next = e, at;
  }
  function nt() {
    if (qe === null) {
      var e = Ce.alternate;
      e = e !== null ? e.memoizedState : null;
    } else e = qe.next;
    var t = at === null ? Ce.memoizedState : at.next;
    if (t !== null)
      at = t, qe = e;
    else {
      if (e === null)
        throw Ce.alternate === null ? Error(c(467)) : Error(c(310));
      qe = e, e = {
        memoizedState: qe.memoizedState,
        baseState: qe.baseState,
        baseQueue: qe.baseQueue,
        queue: qe.queue,
        next: null
      }, at === null ? Ce.memoizedState = at = e : at = at.next = e;
    }
    return at;
  }
  function Pi() {
    return { lastEffect: null, events: null, stores: null, memoCache: null };
  }
  function mr(e) {
    var t = dr;
    return dr += 1, lo === null && (lo = []), e = $v(lo, e, t), t = Ce, (at === null ? t.memoizedState : at.next) === null && (t = t.alternate, ie.H = t === null || t.memoizedState === null ? Ip : Vp), e;
  }
  function Gi(e) {
    if (e !== null && typeof e == "object") {
      if (typeof e.then == "function") return mr(e);
      if (e.$$typeof === X) return;
      if (e.$$typeof === ae) return bt(e);
    }
    throw Error(c(438, String(e)));
  }
  function _s(e) {
    var t = null, n = Ce.updateQueue;
    if (n !== null && (t = n.memoCache), t == null) {
      var l = Ce.alternate;
      l !== null && (l = l.updateQueue, l !== null && (l = l.memoCache, l != null && (t = {
        data: l.data.map(function(r) {
          return r.slice();
        }),
        index: 0
      })));
    }
    if (t == null && (t = { data: [], index: 0 }), n === null && (n = Pi(), Ce.updateQueue = n), n.memoCache = t, n = t.data[t.index], n === void 0)
      for (n = t.data[t.index] = Array(e), l = 0; l < e; l++)
        n[l] = je;
    return t.index++, n;
  }
  function $n(e, t) {
    return typeof t == "function" ? t(e) : t;
  }
  function Ii(e) {
    var t = nt();
    return Os(t, qe, e);
  }
  function Os(e, t, n) {
    var l = e.queue;
    if (l === null) throw Error(c(311));
    l.lastRenderedReducer = n;
    var r = e.baseQueue, u = l.pending;
    if (u !== null) {
      if (r !== null) {
        var p = r.next;
        r.next = u.next, u.next = p;
      }
      t.baseQueue = r = u, l.pending = null;
    }
    if (u = e.baseState, r === null) e.memoizedState = u;
    else {
      t = r.next;
      var S = p = null, O = null, k = t, V = !1;
      do {
        var Q = k.lane & -536870913;
        if (Q !== k.lane ? (Ne & Q) === Q : (Fn & Q) === Q) {
          var j = k.revertLane;
          if (j === 0)
            O !== null && (O = O.next = {
              lane: 0,
              revertLane: 0,
              gesture: null,
              action: k.action,
              hasEagerState: k.hasEagerState,
              eagerState: k.eagerState,
              next: null
            }), Q === ma && (V = !0);
          else if ((Fn & j) === j) {
            k = k.next, j === ma && (V = !0);
            continue;
          } else
            Q = {
              lane: 0,
              revertLane: k.revertLane,
              gesture: null,
              action: k.action,
              hasEagerState: k.hasEagerState,
              eagerState: k.eagerState,
              next: null
            }, O === null ? (S = O = Q, p = u) : O = O.next = Q, Ce.lanes |= j, Nl |= j;
          Q = k.action, ya && n(u, Q), u = k.hasEagerState ? k.eagerState : n(u, Q);
        } else
          j = {
            lane: Q,
            revertLane: k.revertLane,
            gesture: k.gesture,
            action: k.action,
            hasEagerState: k.hasEagerState,
            eagerState: k.eagerState,
            next: null
          }, O === null ? (S = O = j, p = u) : O = O.next = j, Ce.lanes |= Q, Nl |= Q;
        k = k.next;
      } while (k !== null && k !== t);
      if (O === null ? p = u : O.next = S, !Xt(u, e.memoizedState) && (ot = !0, V && (n = Wa, n !== null)))
        throw n;
      e.memoizedState = u, e.baseState = p, e.baseQueue = O, l.lastRenderedState = u;
    }
    return r === null && (l.lanes = 0), [e.memoizedState, l.dispatch];
  }
  function Rs(e) {
    var t = nt(), n = t.queue;
    if (n === null) throw Error(c(311));
    n.lastRenderedReducer = e;
    var l = n.dispatch, r = n.pending, u = t.memoizedState;
    if (r !== null) {
      n.pending = null;
      var p = r = r.next;
      do
        u = e(u, p.action), p = p.next;
      while (p !== r);
      Xt(u, t.memoizedState) || (ot = !0), t.memoizedState = u, t.baseQueue === null && (t.baseState = u), n.lastRenderedState = u;
    }
    return [u, l];
  }
  function cp(e, t, n) {
    var l = Ce, r = nt(), u = Te;
    if (u) {
      if (n === void 0) throw Error(c(407));
      n = n();
    } else n = t();
    var p = !Xt(
      (qe || r).memoizedState,
      n
    );
    if (p && (r.memoizedState = n, ot = !0), r = r.queue, Ms(fp.bind(null, l, r, e), [
      e
    ]), e = r.getSnapshot !== t || p || at !== null && (at.memoizedState.tag & 1) !== 0, ao(
      e ? 9 : 8,
      { destroy: void 0 },
      sp.bind(null, l, r, n, t),
      null
    ), e) {
      if (l.flags |= 2048, Xe === null) throw Error(c(349));
      u || (Fn & 127) !== 0 || up(l, t, n);
    }
    return n;
  }
  function up(e, t, n) {
    e.flags |= 16384, e = { getSnapshot: t, value: n }, t = Ce.updateQueue, t === null ? (t = Pi(), Ce.updateQueue = t, t.stores = [e]) : (n = t.stores, n === null ? t.stores = [e] : n.push(e));
  }
  function sp(e, t, n, l) {
    t.value = n, t.getSnapshot = l, dp(t) && mp(e);
  }
  function fp(e, t, n) {
    return n(function() {
      dp(t) && mp(e);
    });
  }
  function dp(e) {
    var t = e.getSnapshot;
    e = e.value;
    try {
      var n = t();
      return !Xt(e, n);
    } catch {
      return !0;
    }
  }
  function mp(e) {
    var t = ia(e, 2);
    t !== null && kt(t, e, 2);
  }
  function As(e) {
    var t = Rt();
    if (typeof e == "function") {
      var n = e;
      if (e = n(), ya) {
        ml(!0);
        try {
          n();
        } finally {
          ml(!1);
        }
      }
    }
    return t.memoizedState = t.baseState = e, t.queue = {
      pending: null,
      lanes: 0,
      dispatch: null,
      lastRenderedReducer: $n,
      lastRenderedState: e
    }, t;
  }
  function vp(e, t, n, l) {
    return e.baseState = n, Os(
      e,
      qe,
      typeof l == "function" ? l : $n
    );
  }
  function i1(e, t, n, l, r) {
    if (qi(e)) throw Error(c(485));
    if (e = t.action, e !== null) {
      var u = {
        payload: r,
        action: e,
        next: null,
        isTransition: !0,
        status: "pending",
        value: null,
        reason: null,
        listeners: [],
        then: function(p) {
          u.listeners.push(p);
        }
      };
      ie.T !== null ? n(!0) : u.isTransition = !1, l(u), n = t.pending, n === null ? (u.next = t.pending = u, pp(t, u)) : (u.next = n.next, t.pending = n.next = u);
    }
  }
  function pp(e, t) {
    var n = t.action, l = t.payload, r = e.state;
    if (t.isTransition) {
      var u = ie.T, p = {};
      p.types = u !== null ? u.types : null, ie.T = p;
      try {
        var S = n(r, l), O = ie.S;
        O !== null && O(p, S), hp(e, t, S);
      } catch (k) {
        Ns(e, t, k);
      } finally {
        u !== null && p.types !== null && (u.types = p.types), ie.T = u;
      }
    } else
      try {
        u = n(r, l), hp(e, t, u);
      } catch (k) {
        Ns(e, t, k);
      }
  }
  function hp(e, t, n) {
    n !== null && typeof n == "object" && typeof n.then == "function" ? n.then(
      function(l) {
        gp(e, t, l);
      },
      function(l) {
        return Ns(e, t, l);
      }
    ) : gp(e, t, n);
  }
  function gp(e, t, n) {
    t.status = "fulfilled", t.value = n, yp(t), e.state = n, t = e.pending, t !== null && (n = t.next, n === t ? e.pending = null : (n = n.next, t.next = n, pp(e, n)));
  }
  function Ns(e, t, n) {
    var l = e.pending;
    if (e.pending = null, l !== null) {
      l = l.next;
      do
        t.status = "rejected", t.reason = n, yp(t), t = t.next;
      while (t !== l);
    }
    e.action = null;
  }
  function yp(e) {
    e = e.listeners;
    for (var t = 0; t < e.length; t++) (0, e[t])();
  }
  function bp(e, t) {
    return t;
  }
  function Sp(e, t) {
    if (Te) {
      var n = Xe.formState;
      if (n !== null) {
        e: {
          var l = Ce;
          if (Te) {
            if (Ke) {
              t: {
                for (var r = Ke, u = rn; r.nodeType !== 8; ) {
                  if (!u) {
                    r = null;
                    break t;
                  }
                  if (r = un(
                    r.nextSibling
                  ), r === null) {
                    r = null;
                    break t;
                  }
                }
                u = r.data, r = u === "F!" || u === "F" ? r : null;
              }
              if (r) {
                Ke = un(
                  r.nextSibling
                ), l = r.data === "F!";
                break e;
              }
            }
            yl(l);
          }
          l = !1;
        }
        l && (t = n[0]);
      }
    }
    return n = Rt(), n.memoizedState = n.baseState = t, l = {
      pending: null,
      lanes: 0,
      dispatch: null,
      lastRenderedReducer: bp,
      lastRenderedState: t
    }, n.queue = l, n = kp.bind(
      null,
      Ce,
      l
    ), l.dispatch = n, l = As(!1), u = Ls.bind(
      null,
      Ce,
      !1,
      l.queue
    ), l = Rt(), r = {
      state: t,
      dispatch: null,
      action: e,
      pending: null
    }, l.queue = r, n = i1.bind(
      null,
      Ce,
      r,
      u,
      n
    ), r.dispatch = n, l.memoizedState = e, [t, n, !1];
  }
  function Ep(e) {
    var t = nt();
    return Cp(t, qe, e);
  }
  function Cp(e, t, n) {
    if (t = Os(
      e,
      t,
      bp
    )[0], e = Ii($n)[0], typeof t == "object" && t !== null && typeof t.then == "function")
      try {
        var l = mr(t);
      } catch (p) {
        throw p === eo ? Di : p;
      }
    else l = t;
    t = nt();
    var r = t.queue, u = r.dispatch;
    return n !== t.memoizedState && (Ce.flags |= 2048, ao(
      9,
      { destroy: void 0 },
      c1.bind(null, r, n),
      null
    )), [l, u, e];
  }
  function c1(e, t) {
    e.action = t;
  }
  function xp(e) {
    var t = nt(), n = qe;
    if (n !== null)
      return Cp(t, n, e);
    nt(), t = t.memoizedState, n = nt();
    var l = n.queue.dispatch;
    return n.memoizedState = e, [t, l, !1];
  }
  function ao(e, t, n, l) {
    return e = { tag: e, create: n, deps: l, inst: t, next: null }, t = Ce.updateQueue, t === null && (t = Pi(), Ce.updateQueue = t), n = t.lastEffect, n === null ? t.lastEffect = e.next = e : (l = n.next, n.next = e, e.next = l, t.lastEffect = e), e;
  }
  function wp() {
    return nt().memoizedState;
  }
  function Vi(e, t, n, l) {
    var r = Rt();
    Ce.flags |= e, r.memoizedState = ao(
      1 | t,
      { destroy: void 0 },
      n,
      l === void 0 ? null : l
    );
  }
  function Yi(e, t, n, l) {
    var r = nt();
    l = l === void 0 ? null : l;
    var u = r.memoizedState.inst;
    qe !== null && l !== null && Es(l, qe.memoizedState.deps) ? r.memoizedState = ao(t, u, n, l) : (Ce.flags |= e, r.memoizedState = ao(
      1 | t,
      u,
      n,
      l
    ));
  }
  function Tp(e, t) {
    Vi(8390656, 8, e, t);
  }
  function Ms(e, t) {
    Yi(2048, 8, e, t);
  }
  function u1(e) {
    Ce.flags |= 4;
    var t = Ce.updateQueue;
    if (t === null)
      t = Pi(), Ce.updateQueue = t, t.events = [e];
    else {
      var n = t.events;
      n === null ? t.events = [e] : n.push(e);
    }
  }
  function _p(e) {
    var t = nt().memoizedState;
    return u1({ ref: t, nextImpl: e }), function() {
      if ((He & 2) !== 0) throw Error(c(440));
      return t.impl.apply(void 0, arguments);
    };
  }
  function Op(e, t) {
    return Yi(4, 2, e, t);
  }
  function Rp(e, t) {
    return Yi(4, 4, e, t);
  }
  function Ap(e, t) {
    if (typeof t == "function") {
      e = e();
      var n = t(e);
      return function() {
        typeof n == "function" ? n() : t(null);
      };
    }
    if (t != null)
      return e = e(), t.current = e, function() {
        t.current = null;
      };
  }
  function Np(e, t, n) {
    n = n != null ? n.concat([e]) : null, Yi(4, 4, Ap.bind(null, t, e), n);
  }
  function Ds() {
  }
  function Mp(e, t) {
    var n = nt();
    t = t === void 0 ? null : t;
    var l = n.memoizedState;
    return t !== null && Es(t, l[1]) ? l[0] : (n.memoizedState = [e, t], e);
  }
  function Dp(e, t) {
    var n = nt();
    t = t === void 0 ? null : t;
    var l = n.memoizedState;
    if (t !== null && Es(t, l[1]))
      return l[0];
    if (l = e(), ya) {
      ml(!0);
      try {
        e();
      } finally {
        ml(!1);
      }
    }
    return n.memoizedState = [l, t], l;
  }
  function zs(e, t, n) {
    return n === void 0 || (Fn & 1073741824) !== 0 && (Ne & 261930) === 0 ? e.memoizedState = t : (e.memoizedState = n, e = Ih(), Ce.lanes |= e, Nl |= e, n);
  }
  function zp(e, t, n, l) {
    return Xt(n, t) ? n : wl.current !== null ? (e = zs(e, n, l), Xt(e, t) || (ot = !0), e) : (Fn & 106) === 0 || (Fn & 1073741824) !== 0 && (Ne & 261930) === 0 ? (ot = !0, e.memoizedState = n) : (e = Ih(), Ce.lanes |= e, Nl |= e, t);
  }
  function Up(e, t, n, l, r) {
    var u = se.p;
    se.p = u !== 0 && 8 > u ? u : 8;
    var p = ie.T, S = {};
    S.types = p !== null ? p.types : null, ie.T = S, Ls(e, !1, t, n);
    try {
      var O = r(), k = ie.S;
      if (k !== null && k(S, O), O !== null && typeof O == "object" && typeof O.then == "function") {
        var V = a1(
          O,
          l
        );
        vr(
          e,
          t,
          V,
          $t(e)
        );
      } else
        vr(
          e,
          t,
          l,
          $t(e)
        );
    } catch (Q) {
      vr(
        e,
        t,
        { then: function() {
        }, status: "rejected", reason: Q },
        $t()
      );
    } finally {
      se.p = u, p !== null && S.types !== null && (p.types = S.types), ie.T = p;
    }
  }
  function s1() {
  }
  function Us(e, t, n, l) {
    if (e.tag !== 5) throw Error(c(476));
    var r = jp(e).queue;
    Up(
      e,
      r,
      t,
      ye,
      n === null ? s1 : function() {
        return Lp(e), n(l);
      }
    );
  }
  function jp(e) {
    var t = e.memoizedState;
    if (t !== null) return t;
    t = {
      memoizedState: ye,
      baseState: ye,
      baseQueue: null,
      queue: {
        pending: null,
        lanes: 0,
        dispatch: null,
        lastRenderedReducer: $n,
        lastRenderedState: ye
      },
      next: null
    };
    var n = {};
    return t.next = {
      memoizedState: n,
      baseState: n,
      baseQueue: null,
      queue: {
        pending: null,
        lanes: 0,
        dispatch: null,
        lastRenderedReducer: $n,
        lastRenderedState: n
      },
      next: null
    }, e.memoizedState = t, e = e.alternate, e !== null && (e.memoizedState = t), t;
  }
  function Lp(e) {
    var t = jp(e);
    t.next === null && (t = e.alternate.memoizedState), vr(
      e,
      t.next.queue,
      {},
      $t()
    );
  }
  function js() {
    return bt(wo);
  }
  function Hp() {
    return nt().memoizedState;
  }
  function Bp() {
    return nt().memoizedState;
  }
  function f1(e) {
    for (var t = e.return; t !== null; ) {
      switch (t.tag) {
        case 24:
        case 3:
          var n = $t();
          e = Cl(n);
          var l = xl(t, e, n);
          l !== null && (kt(l, t, n), cr(l, t, n)), t = { cache: us() }, e.payload = t;
          return;
      }
      t = t.return;
    }
  }
  function d1(e, t, n) {
    var l = $t();
    n = {
      lane: l,
      revertLane: 0,
      gesture: null,
      action: n,
      hasEagerState: !1,
      eagerState: null,
      next: null
    }, qi(e) ? Pp(t, n) : (n = es(e, t, n, l), n !== null && (kt(n, e, l), Gp(n, t, l)));
  }
  function kp(e, t, n) {
    var l = $t();
    vr(e, t, n, l);
  }
  function vr(e, t, n, l) {
    var r = {
      lane: l,
      revertLane: 0,
      gesture: null,
      action: n,
      hasEagerState: !1,
      eagerState: null,
      next: null
    };
    if (qi(e)) Pp(t, r);
    else {
      var u = e.alternate;
      if (e.lanes === 0 && (u === null || u.lanes === 0) && (u = t.lastRenderedReducer, u !== null))
        try {
          var p = t.lastRenderedState, S = u(p, n);
          if (r.hasEagerState = !0, r.eagerState = S, Xt(S, p))
            return Ci(e, t, r, 0), Xe === null && Ei(), !1;
        } catch {
        }
      if (n = es(e, t, r, l), n !== null)
        return kt(n, e, l), Gp(n, t, l), !0;
    }
    return !1;
  }
  function Ls(e, t, n, l) {
    if (l = {
      lane: 2,
      revertLane: Of(),
      gesture: null,
      action: l,
      hasEagerState: !1,
      eagerState: null,
      next: null
    }, qi(e)) {
      if (t) throw Error(c(479));
    } else
      t = es(
        e,
        n,
        l,
        2
      ), t !== null && kt(t, e, 2);
  }
  function qi(e) {
    var t = e.alternate;
    return e === Ce || t !== null && t === Ce;
  }
  function Pp(e, t) {
    no = Bi = !0;
    var n = e.pending;
    n === null ? t.next = t : (t.next = n.next, n.next = t), e.pending = t;
  }
  function Gp(e, t, n) {
    if ((n & 4194048) !== 0) {
      var l = t.lanes;
      l &= e.pendingLanes, n |= l, t.lanes = n, Im(e, n);
    }
  }
  var Xi = {
    readContext: bt,
    use: Gi,
    useCallback: We,
    useContext: We,
    useEffect: We,
    useImperativeHandle: We,
    useLayoutEffect: We,
    useInsertionEffect: We,
    useMemo: We,
    useReducer: We,
    useRef: We,
    useState: We,
    useDebugValue: We,
    useDeferredValue: We,
    useTransition: We,
    useSyncExternalStore: We,
    useId: We,
    useHostTransitionStatus: We,
    useFormState: We,
    useActionState: We,
    useOptimistic: We,
    useMemoCache: We,
    useCacheRefresh: We,
    useEffectEvent: We
  }, Ip = {
    readContext: bt,
    use: Gi,
    useCallback: function(e, t) {
      return Rt().memoizedState = [
        e,
        t === void 0 ? null : t
      ], e;
    },
    useContext: bt,
    useEffect: Tp,
    useImperativeHandle: function(e, t, n) {
      n = n != null ? n.concat([e]) : null, Vi(
        4194308,
        4,
        Ap.bind(null, t, e),
        n
      );
    },
    useLayoutEffect: function(e, t) {
      return Vi(4194308, 4, e, t);
    },
    useInsertionEffect: function(e, t) {
      Vi(4, 2, e, t);
    },
    useMemo: function(e, t) {
      var n = Rt();
      t = t === void 0 ? null : t;
      var l = e();
      if (ya) {
        ml(!0);
        try {
          e();
        } finally {
          ml(!1);
        }
      }
      return n.memoizedState = [l, t], l;
    },
    useReducer: function(e, t, n) {
      var l = Rt();
      if (n !== void 0) {
        var r = n(t);
        if (ya) {
          ml(!0);
          try {
            n(t);
          } finally {
            ml(!1);
          }
        }
      } else r = t;
      return l.memoizedState = l.baseState = r, e = {
        pending: null,
        lanes: 0,
        dispatch: null,
        lastRenderedReducer: e,
        lastRenderedState: r
      }, l.queue = e, e = e.dispatch = d1.bind(
        null,
        Ce,
        e
      ), [l.memoizedState, e];
    },
    useRef: function(e) {
      var t = Rt();
      return e = { current: e }, t.memoizedState = e;
    },
    useState: function(e) {
      e = As(e);
      var t = e.queue, n = kp.bind(null, Ce, t);
      return t.dispatch = n, [e.memoizedState, n];
    },
    useDebugValue: Ds,
    useDeferredValue: function(e, t) {
      var n = Rt();
      return zs(n, e, t);
    },
    useTransition: function() {
      var e = As(!1);
      return e = Up.bind(
        null,
        Ce,
        e.queue,
        !0,
        !1
      ), Rt().memoizedState = e, [!1, e];
    },
    useSyncExternalStore: function(e, t, n) {
      var l = Ce, r = Rt();
      if (Te) {
        if (n === void 0)
          throw Error(c(407));
        n = n();
      } else {
        if (n = t(), Xe === null)
          throw Error(c(349));
        (Ne & 127) !== 0 || up(l, t, n);
      }
      r.memoizedState = n;
      var u = { value: n, getSnapshot: t };
      return r.queue = u, Tp(fp.bind(null, l, u, e), [
        e
      ]), l.flags |= 2048, ao(
        9,
        { destroy: void 0 },
        sp.bind(
          null,
          l,
          u,
          n,
          t
        ),
        null
      ), n;
    },
    useId: function() {
      var e = Rt(), t = Xe.identifierPrefix;
      if (Te) {
        var n = wn, l = xn;
        n = (l & ~(1 << 32 - Yt(l) - 1)).toString(32) + n, t = "_" + t + "R_" + n, n = ki++, 0 < n && (t += "H" + n.toString(32)), t += "_";
      } else
        n = o1++, t = "_" + t + "r_" + n.toString(32) + "_";
      return e.memoizedState = t;
    },
    useHostTransitionStatus: js,
    useFormState: Sp,
    useActionState: Sp,
    useOptimistic: function(e) {
      var t = Rt();
      t.memoizedState = t.baseState = e;
      var n = {
        pending: null,
        lanes: 0,
        dispatch: null,
        lastRenderedReducer: null,
        lastRenderedState: null
      };
      return t.queue = n, t = Ls.bind(
        null,
        Ce,
        !0,
        n
      ), n.dispatch = t, [e, t];
    },
    useMemoCache: _s,
    useCacheRefresh: function() {
      return Rt().memoizedState = f1.bind(
        null,
        Ce
      );
    },
    useEffectEvent: function(e) {
      var t = Rt(), n = { impl: e };
      return t.memoizedState = n, function() {
        if ((He & 2) !== 0)
          throw Error(c(440));
        return n.impl.apply(void 0, arguments);
      };
    }
  }, Vp = {
    readContext: bt,
    use: Gi,
    useCallback: Mp,
    useContext: bt,
    useEffect: Ms,
    useImperativeHandle: Np,
    useInsertionEffect: Op,
    useLayoutEffect: Rp,
    useMemo: Dp,
    useReducer: Ii,
    useRef: wp,
    useState: function() {
      return Ii($n);
    },
    useDebugValue: Ds,
    useDeferredValue: function(e, t) {
      var n = nt();
      return zp(
        n,
        qe.memoizedState,
        e,
        t
      );
    },
    useTransition: function() {
      var e = Ii($n)[0], t = nt().memoizedState;
      return [
        typeof e == "boolean" ? e : mr(e),
        t
      ];
    },
    useSyncExternalStore: cp,
    useId: Hp,
    useHostTransitionStatus: js,
    useFormState: Ep,
    useActionState: Ep,
    useOptimistic: function(e, t) {
      var n = nt();
      return vp(n, qe, e, t);
    },
    useMemoCache: _s,
    useCacheRefresh: Bp,
    useEffectEvent: _p
  }, m1 = {
    readContext: bt,
    use: Gi,
    useCallback: Mp,
    useContext: bt,
    useEffect: Ms,
    useImperativeHandle: Np,
    useInsertionEffect: Op,
    useLayoutEffect: Rp,
    useMemo: Dp,
    useReducer: Rs,
    useRef: wp,
    useState: function() {
      return Rs($n);
    },
    useDebugValue: Ds,
    useDeferredValue: function(e, t) {
      var n = nt();
      return qe === null ? zs(n, e, t) : zp(
        n,
        qe.memoizedState,
        e,
        t
      );
    },
    useTransition: function() {
      var e = Rs($n)[0], t = nt().memoizedState;
      return [
        typeof e == "boolean" ? e : mr(e),
        t
      ];
    },
    useSyncExternalStore: cp,
    useId: Hp,
    useHostTransitionStatus: js,
    useFormState: xp,
    useActionState: xp,
    useOptimistic: function(e, t) {
      var n = nt();
      return qe !== null ? vp(n, qe, e, t) : (n.baseState = e, [e, n.queue.dispatch]);
    },
    useMemoCache: _s,
    useCacheRefresh: Bp,
    useEffectEvent: _p
  };
  function Hs(e, t, n, l) {
    t = e.memoizedState, n = n(l, t), n = n == null ? t : B({}, t, n), e.memoizedState = n, e.lanes === 0 && (e.updateQueue.baseState = n);
  }
  var Bs = {
    enqueueSetState: function(e, t, n) {
      e = e._reactInternals;
      var l = $t(), r = Cl(l);
      r.payload = t, n != null && (r.callback = n), t = xl(e, r, l), t !== null && (kt(t, e, l), cr(t, e, l));
    },
    enqueueReplaceState: function(e, t, n) {
      e = e._reactInternals;
      var l = $t(), r = Cl(l);
      r.tag = 1, r.payload = t, n != null && (r.callback = n), t = xl(e, r, l), t !== null && (kt(t, e, l), cr(t, e, l));
    },
    enqueueForceUpdate: function(e, t) {
      e = e._reactInternals;
      var n = $t(), l = Cl(n);
      l.tag = 2, t != null && (l.callback = t), t = xl(e, l, n), t !== null && (kt(t, e, n), cr(t, e, n));
    }
  };
  function Yp(e, t, n, l, r, u, p) {
    return e = e.stateNode, typeof e.shouldComponentUpdate == "function" ? e.shouldComponentUpdate(l, u, p) : t.prototype && t.prototype.isPureReactComponent ? !er(n, l) || !er(r, u) : !0;
  }
  function qp(e, t, n, l) {
    e = t.state, typeof t.componentWillReceiveProps == "function" && t.componentWillReceiveProps(n, l), typeof t.UNSAFE_componentWillReceiveProps == "function" && t.UNSAFE_componentWillReceiveProps(n, l), t.state !== e && Bs.enqueueReplaceState(t, t.state, null);
  }
  function ba(e, t) {
    var n = t;
    if ("ref" in t) {
      n = {};
      for (var l in t)
        l !== "ref" && (n[l] = t[l]);
    }
    if (e = e.defaultProps) {
      n === t && (n = B({}, n));
      for (var r in e)
        n[r] === void 0 && (n[r] = e[r]);
    }
    return n;
  }
  function Xp(e) {
    Si(e);
  }
  function Kp(e) {
    console.error(e);
  }
  function Qp(e) {
    Si(e);
  }
  function Ki(e, t) {
    try {
      var n = e.onUncaughtError;
      n(t.value, { componentStack: t.stack });
    } catch (l) {
      setTimeout(function() {
        throw l;
      });
    }
  }
  function Zp(e, t, n) {
    try {
      var l = e.onCaughtError;
      l(n.value, {
        componentStack: n.stack,
        errorBoundary: t.tag === 1 ? t.stateNode : null
      });
    } catch (r) {
      setTimeout(function() {
        throw r;
      });
    }
  }
  function ks(e, t, n) {
    return n = Cl(n), n.tag = 3, n.payload = { element: null }, n.callback = function() {
      Ki(e, t);
    }, n;
  }
  function Fp(e) {
    return e = Cl(e), e.tag = 3, e;
  }
  function $p(e, t, n, l) {
    var r = n.type.getDerivedStateFromError;
    if (typeof r == "function") {
      var u = l.value;
      e.payload = function() {
        return r(u);
      }, e.callback = function() {
        Zp(t, n, l);
      };
    }
    var p = n.stateNode;
    p !== null && typeof p.componentDidCatch == "function" && (e.callback = function() {
      Zp(t, n, l), typeof r != "function" && (Ml === null ? Ml = /* @__PURE__ */ new Set([this]) : Ml.add(this));
      var S = l.stack;
      this.componentDidCatch(l.value, {
        componentStack: S !== null ? S : ""
      });
    });
  }
  function v1(e, t, n, l, r) {
    if (n.flags |= 32768, l !== null && typeof l == "object" && typeof l.then == "function") {
      if (t = n.alternate, t !== null && fa(
        t,
        n,
        r,
        !0
      ), n = St.current, n !== null) {
        switch (n.tag) {
          case 31:
          case 13:
          case 19:
            return _t === null ? vc() : n.alternate === null && et === 0 && (et = 3), n.flags &= -257, n.flags |= 65536, n.lanes = r, l === zi ? n.flags |= 16384 : (t = n.updateQueue, t === null ? n.updateQueue = /* @__PURE__ */ new Set([l]) : t.add(l), wf(e, l, r)), !1;
          case 22:
            return n.flags |= 65536, l === zi ? n.flags |= 16384 : (t = n.updateQueue, t === null ? (t = {
              transitions: null,
              markerInstances: null,
              retryQueue: /* @__PURE__ */ new Set([l])
            }, n.updateQueue = t) : (n = t.retryQueue, n === null ? t.retryQueue = /* @__PURE__ */ new Set([l]) : n.add(l)), wf(e, l, r)), !1;
        }
        throw Error(c(435, n.tag));
      }
      return wf(e, l, r), vc(), !1;
    }
    if (Te)
      return t = St.current, t !== null ? ((t.flags & 65536) === 0 && (t.flags |= 256), t.flags |= 65536, t.lanes = r, l !== os && (e = Error(c(422), { cause: l }), lr(ln(e, n)))) : (l !== os && (t = Error(c(423), {
        cause: l
      }), lr(
        ln(t, n)
      )), e = e.current.alternate, e.flags |= 65536, r &= -r, e.lanes |= r, l = ln(l, n), r = ks(
        e.stateNode,
        l,
        r
      ), ps(e, r), et !== 4 && (et = 2)), !1;
    var u = Error(c(520), { cause: l });
    if (u = ln(u, n), Cr === null ? Cr = [u] : Cr.push(u), et !== 4 && (et = 2), t === null) return !0;
    l = ln(l, n), n = t;
    do {
      switch (n.tag) {
        case 3:
          return n.flags |= 65536, e = r & -r, n.lanes |= e, e = ks(n.stateNode, l, e), ps(n, e), !1;
        case 1:
          if (t = n.type, u = n.stateNode, (n.flags & 128) === 0 && (typeof t.getDerivedStateFromError == "function" || u !== null && typeof u.componentDidCatch == "function" && (Ml === null || !Ml.has(u))))
            return n.flags |= 65536, r &= -r, n.lanes |= r, r = Fp(r), $p(
              r,
              e,
              n,
              l
            ), ps(n, r), !1;
          break;
        case 22:
          if (n.memoizedState !== null)
            return n.flags |= 65536, !1;
      }
      n = n.return;
    } while (n !== null);
    return !1;
  }
  var Ps = Error(c(461)), ot = !1;
  function ut(e, t, n, l) {
    t.child = e === null ? tp(t, null, n, l) : ga(
      t,
      e.child,
      n,
      l
    );
  }
  function Jp(e, t, n, l, r) {
    n = n.render;
    var u = t.ref;
    if ("ref" in l) {
      var p = {};
      for (var S in l)
        S !== "ref" && (p[S] = l[S]);
    } else p = l;
    return da(t), l = Cs(
      e,
      t,
      n,
      p,
      u,
      r
    ), S = xs(), e !== null && !ot ? (ws(e, t, r), Jn(e, t, r)) : (Te && S && _i(t), t.flags |= 1, ut(e, t, l, r), t.child);
  }
  function Wp(e, t, n, l, r) {
    if (e === null) {
      var u = n.type;
      return typeof u == "function" && !ts(u) && u.defaultProps === void 0 && n.compare === null ? (t.tag = 15, t.type = u, eh(
        e,
        t,
        u,
        l,
        r
      )) : (e = wi(
        n.type,
        null,
        l,
        t,
        t.mode,
        r
      ), e.ref = t.ref, e.return = t, t.child = e);
    }
    if (u = e.child, !Qs(e, r)) {
      var p = u.memoizedProps;
      if (n = n.compare, n = n !== null ? n : er, n(p, l) && e.ref === t.ref)
        return Jn(e, t, r);
    }
    return t.flags |= 1, e = Xn(u, l), e.ref = t.ref, e.return = t, t.child = e;
  }
  function eh(e, t, n, l, r) {
    if (e !== null) {
      var u = e.memoizedProps;
      if (er(u, l) && e.ref === t.ref)
        if (ot = !1, t.pendingProps = l = u, Qs(e, r))
          (e.flags & 131072) !== 0 && (ot = !0);
        else
          return t.lanes = e.lanes, Jn(e, t, r);
    }
    return Gs(
      e,
      t,
      n,
      l,
      r
    );
  }
  function th(e, t, n, l) {
    var r = l.children, u = e !== null ? e.memoizedState : null;
    if (e === null && t.stateNode === null && (t.stateNode = {
      _visibility: 1,
      _pendingMarkers: null,
      _retryCache: null,
      _transitions: null
    }), l.mode === "hidden") {
      if ((t.flags & 128) !== 0) {
        if (u = u !== null ? u.baseLanes | n : n, e !== null) {
          for (l = t.child = e.child, r = 0; l !== null; )
            r = r | l.lanes | l.childLanes, l = l.sibling;
          l = r & ~u;
        } else l = 0, t.child = null;
        return nh(
          e,
          t,
          u,
          n,
          l
        );
      }
      if ((n & 536870912) !== 0)
        t.memoizedState = { baseLanes: 0, cachePool: null }, e !== null && Mi(
          t,
          u !== null ? u.cachePool : null
        ), u !== null ? ap(t, u) : gs(), op(t);
      else
        return l = t.lanes = 536870912, nh(
          e,
          t,
          u !== null ? u.baseLanes | n : n,
          n,
          l
        );
    } else
      u !== null ? (Mi(t, u.cachePool), ap(t, u), _l(), t.memoizedState = null) : (e !== null && Mi(t, null), gs(), _l());
    return ut(e, t, r, n), t.child;
  }
  function pr(e, t) {
    return e !== null && e.tag === 22 || t.stateNode !== null || (t.stateNode = {
      _visibility: 1,
      _pendingMarkers: null,
      _retryCache: null,
      _transitions: null
    }), t.sibling;
  }
  function nh(e, t, n, l, r) {
    var u = fs();
    return u = u === null ? null : { parent: lt._currentValue, pool: u }, t.memoizedState = {
      baseLanes: n,
      cachePool: u
    }, e !== null && Mi(t, null), gs(), op(t), e !== null && fa(e, t, l, !0), t.childLanes = r, null;
  }
  function Qi(e, t) {
    return t = Zi(
      { mode: t.mode, children: t.children },
      e.mode
    ), t.ref = e.ref, e.child = t, t.return = e, t;
  }
  function lh(e, t, n) {
    return ga(t, e.child, null, n), e = Qi(t, t.pendingProps), e.flags |= 2, Kt(t), t.memoizedState = null, e;
  }
  function p1(e, t, n) {
    var l = t.pendingProps, r = (t.flags & 128) !== 0;
    if (t.flags &= -129, e === null) {
      if (Te) {
        if (l.mode === "hidden")
          return e = Qi(t, l), t.lanes = 536870912, e.memoizedState = { baseLanes: 0, cachePool: null }, pr(null, e);
        if (bs(t), (e = Ke) ? (e = Ag(
          e,
          rn
        ), e = e !== null && e.data === "&" ? e : null, e !== null && (t.memoizedState = {
          dehydrated: e,
          treeContext: hl !== null ? { id: xn, overflow: wn } : null,
          retryLane: 536870912,
          hydrationErrors: null
        }, n = Pv(e), n.return = t, t.child = n, vt = t, Ke = null)) : e = null, e === null) throw yl(t);
        return t.lanes = 536870912, null;
      }
      return Qi(t, l);
    }
    var u = e.memoizedState;
    if (u !== null) {
      var p = u.dehydrated;
      if (bs(t), r)
        if (t.flags & 256)
          t.flags &= -257, t = lh(
            e,
            t,
            n
          );
        else if (t.memoizedState !== null)
          t.child = e.child, t.flags |= 128, t = null;
        else throw Error(c(558));
      else if (ot || fa(e, t, n, !1), r = (n & e.childLanes) !== 0, ot || r) {
        if (wl.current === null) {
          if (l = Xe, l !== null && (p = Vm(l, n), p !== 0 && p !== u.retryLane))
            throw u.retryLane = p, ia(e, p), kt(l, e, p), Ps;
          vc();
        }
        t = lh(
          e,
          t,
          n
        );
      } else
        e = u.treeContext, Ke = un(p.nextSibling), vt = t, Te = !0, gl = null, rn = !1, e !== null && Vv(t, e), t = Qi(t, l), t.flags |= 134221824;
      return t;
    }
    return e = Xn(e.child, {
      mode: l.mode,
      children: l.children
    }), e.ref = t.ref, t.child = e, e.return = t, e;
  }
  function oo(e, t) {
    var n = t.ref;
    if (n === null)
      e !== null && e.ref !== null && (t.flags |= 4194816);
    else {
      if (typeof n != "function" && typeof n != "object")
        throw Error(c(284));
      (e === null || e.ref !== n) && (t.flags |= 4194816);
    }
  }
  function Gs(e, t, n, l, r) {
    return da(t), n = Cs(
      e,
      t,
      n,
      l,
      void 0,
      r
    ), l = xs(), e !== null && !ot ? (ws(e, t, r), Jn(e, t, r)) : (Te && l && _i(t), t.flags |= 1, ut(e, t, n, r), t.child);
  }
  function ah(e, t, n, l, r, u) {
    return da(t), t.updateQueue = null, n = ip(
      t,
      l,
      n,
      r
    ), rp(e), l = xs(), e !== null && !ot ? (ws(e, t, u), Jn(e, t, u)) : (Te && l && _i(t), t.flags |= 1, ut(e, t, n, u), t.child);
  }
  function oh(e, t, n, l, r) {
    if (da(t), t.stateNode === null) {
      var u = Za, p = n.contextType;
      typeof p == "object" && p !== null && (u = bt(p)), u = new n(l, u), t.memoizedState = u.state !== null && u.state !== void 0 ? u.state : null, u.updater = Bs, t.stateNode = u, u._reactInternals = t, u = t.stateNode, u.props = l, u.state = t.memoizedState, u.refs = {}, ms(t), p = n.contextType, u.context = typeof p == "object" && p !== null ? bt(p) : Za, u.state = t.memoizedState, p = n.getDerivedStateFromProps, typeof p == "function" && (Hs(
        t,
        n,
        p,
        l
      ), u.state = t.memoizedState), typeof n.getDerivedStateFromProps == "function" || typeof u.getSnapshotBeforeUpdate == "function" || typeof u.UNSAFE_componentWillMount != "function" && typeof u.componentWillMount != "function" || (p = u.state, typeof u.componentWillMount == "function" && u.componentWillMount(), typeof u.UNSAFE_componentWillMount == "function" && u.UNSAFE_componentWillMount(), p !== u.state && Bs.enqueueReplaceState(u, u.state, null), sr(t, l, u, r), ur(), u.state = t.memoizedState), typeof u.componentDidMount == "function" && (t.flags |= 4194308), l = !0;
    } else if (e === null) {
      u = t.stateNode;
      var S = t.memoizedProps, O = ba(n, S);
      u.props = O;
      var k = u.context, V = n.contextType;
      p = Za, typeof V == "object" && V !== null && (p = bt(V));
      var Q = n.getDerivedStateFromProps;
      V = typeof Q == "function" || typeof u.getSnapshotBeforeUpdate == "function", S = t.pendingProps !== S, V || typeof u.UNSAFE_componentWillReceiveProps != "function" && typeof u.componentWillReceiveProps != "function" || (S || k !== p) && qp(
        t,
        u,
        l,
        p
      ), El = !1;
      var j = t.memoizedState;
      u.state = j, sr(t, l, u, r), ur(), k = t.memoizedState, S || j !== k || El ? (typeof Q == "function" && (Hs(
        t,
        n,
        Q,
        l
      ), k = t.memoizedState), (O = El || Yp(
        t,
        n,
        O,
        l,
        j,
        k,
        p
      )) ? (V || typeof u.UNSAFE_componentWillMount != "function" && typeof u.componentWillMount != "function" || (typeof u.componentWillMount == "function" && u.componentWillMount(), typeof u.UNSAFE_componentWillMount == "function" && u.UNSAFE_componentWillMount()), typeof u.componentDidMount == "function" && (t.flags |= 4194308)) : (typeof u.componentDidMount == "function" && (t.flags |= 4194308), t.memoizedProps = l, t.memoizedState = k), u.props = l, u.state = k, u.context = p, l = O) : (typeof u.componentDidMount == "function" && (t.flags |= 4194308), l = !1);
    } else {
      u = t.stateNode, vs(e, t), p = t.memoizedProps, V = ba(n, p), u.props = V, Q = t.pendingProps, j = u.context, k = n.contextType, O = Za, typeof k == "object" && k !== null && (O = bt(k)), S = n.getDerivedStateFromProps, (k = typeof S == "function" || typeof u.getSnapshotBeforeUpdate == "function") || typeof u.UNSAFE_componentWillReceiveProps != "function" && typeof u.componentWillReceiveProps != "function" || (p !== Q || j !== O) && qp(
        t,
        u,
        l,
        O
      ), El = !1, j = t.memoizedState, u.state = j, sr(t, l, u, r), ur();
      var I = t.memoizedState;
      p !== Q || j !== I || El || e !== null && e.dependencies !== null && Ai(e.dependencies) ? (typeof S == "function" && (Hs(
        t,
        n,
        S,
        l
      ), I = t.memoizedState), (V = El || Yp(
        t,
        n,
        V,
        l,
        j,
        I,
        O
      ) || e !== null && e.dependencies !== null && Ai(e.dependencies)) ? (k || typeof u.UNSAFE_componentWillUpdate != "function" && typeof u.componentWillUpdate != "function" || (typeof u.componentWillUpdate == "function" && u.componentWillUpdate(l, I, O), typeof u.UNSAFE_componentWillUpdate == "function" && u.UNSAFE_componentWillUpdate(
        l,
        I,
        O
      )), typeof u.componentDidUpdate == "function" && (t.flags |= 4), typeof u.getSnapshotBeforeUpdate == "function" && (t.flags |= 1024)) : (typeof u.componentDidUpdate != "function" || p === e.memoizedProps && j === e.memoizedState || (t.flags |= 4), typeof u.getSnapshotBeforeUpdate != "function" || p === e.memoizedProps && j === e.memoizedState || (t.flags |= 1024), t.memoizedProps = l, t.memoizedState = I), u.props = l, u.state = I, u.context = O, l = V) : (typeof u.componentDidUpdate != "function" || p === e.memoizedProps && j === e.memoizedState || (t.flags |= 4), typeof u.getSnapshotBeforeUpdate != "function" || p === e.memoizedProps && j === e.memoizedState || (t.flags |= 1024), l = !1);
    }
    return u = l, oo(e, t), l = (t.flags & 128) !== 0, u || l ? (u = t.stateNode, n = l && typeof n.getDerivedStateFromError != "function" ? null : u.render(), t.flags |= 1, e !== null && l ? (t.child = ga(
      t,
      e.child,
      null,
      r
    ), t.child = ga(
      t,
      null,
      n,
      r
    )) : ut(e, t, n, r), t.memoizedState = u.state, e = t.child) : e = Jn(
      e,
      t,
      r
    ), e;
  }
  function rh(e, t, n, l) {
    return ua(), t.flags |= 256, ut(e, t, n, l), t.child;
  }
  var Is = {
    dehydrated: null,
    treeContext: null,
    retryLane: 0,
    hydrationErrors: null
  };
  function Vs(e) {
    return { baseLanes: e, cachePool: Zv() };
  }
  function Ys(e, t, n) {
    return e = e !== null ? e.childLanes & ~n : 0, t && (e |= Ft), e;
  }
  function ih(e, t, n) {
    var l = t.pendingProps, r = !1, u = (t.flags & 128) !== 0, p;
    if ((p = u) || (p = e !== null && e.memoizedState === null ? !1 : (Et.current & 2) !== 0), p && (r = !0, t.flags &= -129), p = (t.flags & 32) !== 0, t.flags &= -33, e === null) {
      if (Te) {
        if (r ? Tl(t) : _l(), (e = Ke) ? (e = Ag(
          e,
          rn
        ), e = e !== null && e.data !== "&" ? e : null, e !== null && (t.memoizedState = {
          dehydrated: e,
          treeContext: hl !== null ? { id: xn, overflow: wn } : null,
          retryLane: 536870912,
          hydrationErrors: null
        }, n = Pv(e), n.return = t, t.child = n, vt = t, Ke = null)) : e = null, e === null) throw yl(t);
        return Yf(e) ? t.lanes = 32 : t.lanes = 536870912, null;
      }
      return u = l.children, l = l.fallback, r ? (_l(), r = t.mode, u = Zi(
        { mode: "hidden", children: u },
        r
      ), l = ca(
        l,
        r,
        n,
        null
      ), u.return = t, l.return = t, u.sibling = l, t.child = u, l = t.child, l.memoizedState = Vs(n), l.childLanes = Ys(
        e,
        p,
        n
      ), t.memoizedState = Is, pr(null, l)) : (Tl(t), qs(t, u));
    }
    var S = e.memoizedState;
    if (S !== null) {
      var O = S.dehydrated;
      if (O !== null)
        return h1(
          e,
          t,
          u,
          p,
          l,
          O,
          S,
          n
        );
    }
    return r ? (_l(), r = l.fallback, u = t.mode, S = e.child, O = S.sibling, l = Xn(S, {
      mode: "hidden",
      children: l.children
    }), l.subtreeFlags = S.subtreeFlags & 1206910976, O !== null ? r = Xn(O, r) : (r = ca(
      r,
      u,
      n,
      null
    ), r.flags |= 2), r.return = t, l.return = t, l.sibling = r, t.child = l, pr(null, l), l = t.child, r = e.child.memoizedState, r === null ? r = Vs(n) : (u = r.cachePool, u !== null ? (S = lt._currentValue, u = u.parent !== S ? { parent: S, pool: S } : u) : u = Zv(), r = {
      baseLanes: r.baseLanes | n,
      cachePool: u
    }), l.memoizedState = r, l.childLanes = Ys(
      e,
      p,
      n
    ), t.memoizedState = Is, pr(e.child, l)) : (Tl(t), n = e.child, e = n.sibling, n = Xn(n, {
      mode: "visible",
      children: l.children
    }), n.return = t, n.sibling = null, e !== null && (p = t.deletions, p === null ? (t.deletions = [e], t.flags |= 16) : p.push(e)), t.child = n, t.memoizedState = null, n);
  }
  function qs(e, t) {
    return t = Zi(
      { mode: "visible", children: t },
      e.mode
    ), t.return = e, e.child = t;
  }
  function Zi(e, t) {
    return e = jt(22, e, null, t), e.lanes = 0, e;
  }
  function Fi(e, t, n) {
    return ga(t, e.child, null, n), e = qs(
      t,
      t.pendingProps.children
    ), e.flags |= 2, t.memoizedState = null, e;
  }
  function h1(e, t, n, l, r, u, p, S) {
    if (n)
      return t.flags & 256 ? (Tl(t), t.flags &= -257, Fi(
        e,
        t,
        S
      )) : t.memoizedState !== null ? (_l(), t.child = e.child, t.flags |= 128, null) : (_l(), u = r.fallback, p = t.mode, r = Zi(
        { mode: "visible", children: r.children },
        p
      ), u = ca(
        u,
        p,
        S,
        null
      ), u.flags |= 2, r.return = t, u.return = t, r.sibling = u, t.child = r, ga(t, e.child, null, S), r = t.child, r.memoizedState = Vs(S), r.childLanes = Ys(
        e,
        l,
        S
      ), t.memoizedState = Is, pr(null, r));
    if (Tl(t), Yf(u)) {
      if (l = u.nextSibling && u.nextSibling.dataset, l) var O = l.dgst;
      return l = O, l !== "" && (r = Error(c(419)), r.stack = "", r.digest = l, lr({ value: r, source: null, stack: null })), Fi(
        e,
        t,
        S
      );
    }
    if (ot || fa(e, t, S, !1), l = (S & e.childLanes) !== 0, ot || l) {
      if (wl.current !== null)
        return Fi(
          e,
          t,
          S
        );
      if (l = Xe, l !== null && (r = Vm(
        l,
        S
      ), r !== 0 && r !== p.retryLane))
        throw p.retryLane = r, ia(e, r), kt(l, e, r), Ps;
      return Vf(u) || vc(), Fi(
        e,
        t,
        S
      );
    }
    return Vf(u) ? (t.flags |= 192, t.child = e.child, null) : (e = p.treeContext, Ke = un(u.nextSibling), vt = t, Te = !0, gl = null, rn = !1, e !== null && Vv(t, e), t = qs(
      t,
      r.children
    ), t.flags |= 134221824, t);
  }
  function ch(e, t, n) {
    e.lanes |= t;
    var l = e.alternate;
    l !== null && (l.lanes |= t), Ri(e.return, t, n);
  }
  function uh(e) {
    for (var t = null; e !== null; ) {
      var n = e.alternate;
      n !== null && Hi(n) === null && (t = e), e = e.sibling;
    }
    return t;
  }
  function $i(e, t, n, l, r, u) {
    var p = e.memoizedState;
    p === null ? e.memoizedState = {
      isBackwards: t,
      rendering: null,
      renderingStartTime: 0,
      last: l,
      tail: n,
      tailMode: r,
      treeForkCount: u
    } : (p.isBackwards = t, p.rendering = null, p.renderingStartTime = 0, p.last = l, p.tail = n, p.tailMode = r, p.treeForkCount = u);
  }
  function Xs(e) {
    var t = e.child;
    for (e.child = null; t !== null; ) {
      var n = t.sibling;
      t.sibling = e.child, e.child = t, t = n;
    }
  }
  function Ks(e, t, n) {
    var l = t.pendingProps, r = l.revealOrder, u = l.tail;
    l = l.children;
    var p = Et.current;
    if (t.flags & 128)
      return fr(t, p), null;
    var S = (p & 2) !== 0;
    if (S ? (p = p & 1 | 2, t.flags |= 128) : p &= 1, fr(t, p), r === "backwards" && e !== null ? (Xs(e), ut(e, t, l, n), Xs(e)) : ut(e, t, l, n), l = Te ? nr : 0, !S && e !== null && (e.flags & 128) !== 0)
      e: for (e = t.child; e !== null; ) {
        if (e.tag === 13)
          e.memoizedState !== null && ch(e, n, t);
        else if (e.tag === 19)
          ch(e, n, t);
        else if (e.child !== null) {
          e.child.return = e, e = e.child;
          continue;
        }
        if (e === t) break e;
        for (; e.sibling === null; ) {
          if (e.return === null || e.return === t)
            break e;
          e = e.return;
        }
        e.sibling.return = e.return, e = e.sibling;
      }
    switch (r) {
      case "backwards":
        n = uh(t.child), n === null ? (r = t.child, t.child = null) : (r = n.sibling, n.sibling = null, Xs(t)), $i(
          t,
          !0,
          r,
          null,
          u,
          l
        );
        break;
      case "unstable_legacy-backwards":
        for (n = null, r = t.child, t.child = null; r !== null; ) {
          if (e = r.alternate, e !== null && Hi(e) === null) {
            t.child = r;
            break;
          }
          e = r.sibling, r.sibling = n, n = r, r = e;
        }
        $i(
          t,
          !0,
          n,
          null,
          u,
          l
        );
        break;
      case "together":
        $i(
          t,
          !1,
          null,
          null,
          void 0,
          l
        );
        break;
      case "independent":
        t.memoizedState = null;
        break;
      default:
        n = uh(t.child), n === null ? (r = t.child, t.child = null) : (r = n.sibling, n.sibling = null), $i(
          t,
          !1,
          r,
          n,
          u,
          l
        );
    }
    return t.child;
  }
  function sh(e, t, n) {
    var l = t.pendingProps;
    return bl(t, t.type, l.value), ut(e, t, l.children, n), t.child;
  }
  function Jn(e, t, n) {
    if (e !== null && (t.dependencies = e.dependencies), Nl |= t.lanes, (n & t.childLanes) === 0)
      if (e !== null) {
        if (fa(
          e,
          t,
          n,
          !1
        ), (n & t.childLanes) === 0)
          return null;
      } else return null;
    if (e !== null && t.child !== e.child)
      throw Error(c(153));
    if (t.child !== null) {
      for (e = t.child, n = Xn(e, e.pendingProps), t.child = n, n.return = t; e.sibling !== null; )
        e = e.sibling, n = n.sibling = Xn(e, e.pendingProps), n.return = t;
      n.sibling = null;
    }
    return t.child;
  }
  function Qs(e, t) {
    return (e.lanes & t) !== 0 ? !0 : (e = e.dependencies, !!(e !== null && Ai(e)));
  }
  function g1(e, t, n) {
    switch (t.tag) {
      case 3:
        ni(t, t.stateNode.containerInfo), bl(t, lt, e.memoizedState.cache), ua();
        break;
      case 27:
      case 5:
        Eu(t);
        break;
      case 4:
        ni(t, t.stateNode.containerInfo);
        break;
      case 10:
        bl(
          t,
          t.type,
          t.memoizedProps.value
        );
        break;
      case 31:
        if (t.memoizedState !== null)
          return t.flags |= 128, bs(t), null;
        break;
      case 13:
        var l = t.memoizedState;
        if (l !== null) {
          if (l.dehydrated !== null)
            return Tl(t), t.flags |= 128, null;
          l = fa(
            e,
            t,
            n,
            !1
          );
          var r = t.child.childLanes;
          return l || (n & r) !== 0 ? ih(e, t, n) : (Tl(t), e = Jn(
            e,
            t,
            n
          ), e !== null ? e.sibling : null);
        }
        Tl(t);
        break;
      case 19:
        if (t.flags & 128)
          return Ks(
            e,
            t,
            n
          );
        if (r = (e.flags & 128) !== 0, l = (n & t.childLanes) !== 0, l || (fa(
          e,
          t,
          n,
          !1
        ), l = (n & t.childLanes) !== 0), r) {
          if (l)
            return Ks(
              e,
              t,
              n
            );
          t.flags |= 128;
        }
        if (r = t.memoizedState, r !== null && (r.rendering = null, r.tail = null, r.lastEffect = null), fr(t, Et.current), l) break;
        return null;
      case 22:
        return t.lanes = 0, th(
          e,
          t,
          n,
          t.pendingProps
        );
      case 24:
        bl(t, lt, e.memoizedState.cache);
    }
    return Jn(e, t, n);
  }
  function fh(e, t, n) {
    if (e !== null)
      if (e.memoizedProps !== t.pendingProps)
        ot = !0;
      else {
        if (!Qs(e, n) && (t.flags & 128) === 0)
          return ot = !1, g1(
            e,
            t,
            n
          );
        ot = (e.flags & 131072) !== 0;
      }
    else
      ot = !1, Te && (t.flags & 1048576) !== 0 && Iv(t, nr, t.index);
    switch (t.lanes = 0, t.tag) {
      case 16:
        e: {
          var l = t.pendingProps;
          if (e = pa(t.elementType), t.type = e, typeof e == "function")
            ts(e) ? (l = ba(e, l), t.tag = 1, t = oh(
              null,
              t,
              e,
              l,
              n
            )) : (t.tag = 0, t = Gs(
              null,
              t,
              e,
              l,
              n
            ));
          else {
            if (e != null) {
              var r = e.$$typeof;
              if (r === L) {
                t.tag = 11, t = Jp(
                  null,
                  t,
                  e,
                  l,
                  n
                );
                break e;
              } else if (r === $) {
                t.tag = 14, t = Wp(
                  null,
                  t,
                  e,
                  l,
                  n
                );
                break e;
              } else if (r === ae) {
                t.tag = 10, t.type = e, t = sh(
                  null,
                  t,
                  n
                );
                break e;
              }
            }
            throw t = ve(e) || e, Error(c(306, t, ""));
          }
        }
        return t;
      case 0:
        return Gs(
          e,
          t,
          t.type,
          t.pendingProps,
          n
        );
      case 1:
        return l = t.type, r = ba(
          l,
          t.pendingProps
        ), oh(
          e,
          t,
          l,
          r,
          n
        );
      case 3:
        e: {
          if (ni(
            t,
            t.stateNode.containerInfo
          ), e === null) throw Error(c(387));
          l = t.pendingProps;
          var u = t.memoizedState;
          r = u.element, vs(e, t), sr(t, l, null, n);
          var p = t.memoizedState;
          if (l = p.cache, bl(t, lt, l), l !== u.cache && cs(
            t,
            [lt],
            n,
            !0
          ), ur(), l = p.element, u.isDehydrated)
            if (u = {
              element: l,
              isDehydrated: !1,
              cache: p.cache
            }, t.updateQueue.baseState = u, t.memoizedState = u, t.flags & 256) {
              t = rh(
                e,
                t,
                l,
                n
              );
              break e;
            } else if (l !== r) {
              r = ln(
                Error(c(424)),
                t
              ), lr(r), t = rh(
                e,
                t,
                l,
                n
              );
              break e;
            } else
              for (e = t.stateNode.containerInfo, e.nodeType === 9 ? e = e.body : e = e.nodeName === "HTML" ? e.ownerDocument.body : e, Ke = un(e.firstChild), vt = t, Te = !0, gl = null, rn = !0, n = tp(
                t,
                null,
                l,
                n
              ), t.child = n; n; )
                n.flags = n.flags & -3 | 134221824, n = n.sibling;
          else {
            if (ua(), l === r) {
              t = Jn(
                e,
                t,
                n
              );
              break e;
            }
            ut(e, t, l, n);
          }
          t = t.child;
        }
        return t;
      case 26:
        return oo(e, t), e === null ? (n = Lg(
          t.type,
          null,
          t.pendingProps,
          null
        )) ? t.memoizedState = n : Te || (t.stateNode = pg(
          t.type,
          t.pendingProps,
          fl.current,
          t
        )) : t.memoizedState = Lg(
          t.type,
          e.memoizedProps,
          t.pendingProps,
          e.memoizedState
        ), null;
      case 27:
        return Eu(t), e === null && Te && (l = t.stateNode = Dg(
          t.type,
          t.pendingProps,
          fl.current
        ), vt = t, rn = !0, r = Ke, Ul(t.type) ? (qf = r, Ke = un(l.firstChild)) : Ke = r), ut(
          e,
          t,
          t.pendingProps.children,
          n
        ), oo(e, t), e === null && (t.flags |= 4194304), t.child;
      case 5:
        return e === null && Te && ((r = l = Ke) && (l = fx(
          l,
          t.type,
          t.pendingProps,
          rn
        ), l !== null ? (t.stateNode = l, vt = t, Ke = un(l.firstChild), rn = !1, r = !0) : r = !1), r || yl(t)), Eu(t), r = t.type, u = t.pendingProps, p = e !== null ? e.memoizedProps : null, l = u.children, Lf(r, u) ? l = null : p !== null && Lf(r, p) && (t.flags |= 32), t.memoizedState !== null && (r = Cs(
          e,
          t,
          r1,
          null,
          null,
          n
        ), wo._currentValue = r), oo(e, t), ut(e, t, l, n), t.child;
      case 6:
        return e === null && Te && ((e = n = Ke) && (n = dx(
          n,
          t.pendingProps,
          rn
        ), n !== null ? (t.stateNode = n, vt = t, Ke = null, e = !0) : e = !1), e || yl(t)), null;
      case 13:
        return ih(e, t, n);
      case 4:
        return ni(
          t,
          t.stateNode.containerInfo
        ), l = t.pendingProps, e === null ? t.child = ga(
          t,
          null,
          l,
          n
        ) : ut(e, t, l, n), t.child;
      case 11:
        return Jp(
          e,
          t,
          t.type,
          t.pendingProps,
          n
        );
      case 7:
        return l = t.pendingProps, oo(e, t), ut(e, t, l, n), t.child;
      case 8:
        return ut(
          e,
          t,
          t.pendingProps.children,
          n
        ), t.child;
      case 12:
        return ut(
          e,
          t,
          t.pendingProps.children,
          n
        ), t.child;
      case 10:
        return sh(e, t, n);
      case 9:
        return r = t.type._context, l = t.pendingProps.children, da(t), r = bt(r), l = l(r), t.flags |= 1, ut(e, t, l, n), t.child;
      case 14:
        return Wp(
          e,
          t,
          t.type,
          t.pendingProps,
          n
        );
      case 15:
        return eh(
          e,
          t,
          t.type,
          t.pendingProps,
          n
        );
      case 19:
        return Ks(e, t, n);
      case 31:
        return p1(e, t, n);
      case 22:
        return th(
          e,
          t,
          n,
          t.pendingProps
        );
      case 24:
        return da(t), l = bt(lt), e === null ? (r = fs(), r === null && (r = Xe, u = us(), r.pooledCache = u, u.refCount++, u !== null && (r.pooledCacheLanes |= n), r = u), t.memoizedState = { parent: l, cache: r }, ms(t), bl(t, lt, r)) : ((e.lanes & n) !== 0 && (vs(e, t), sr(t, null, null, n), ur()), r = e.memoizedState, u = t.memoizedState, r.parent !== l ? (r = { parent: l, cache: l }, t.memoizedState = r, t.lanes === 0 && (t.memoizedState = t.updateQueue.baseState = r), bl(t, lt, l)) : (l = u.cache, bl(t, lt, l), l !== r.cache && cs(
          t,
          [lt],
          n,
          !0
        ))), ut(
          e,
          t,
          t.pendingProps.children,
          n
        ), t.child;
      case 30:
        return t.stateNode === null && (t.stateNode = {
          autoName: null,
          paired: null,
          clones: null,
          ref: null
        }), l = t.pendingProps, l.name != null && l.name !== "auto" ? t.flags |= e === null ? 18882560 : 18874368 : Te && _i(t), e !== null && e.memoizedProps.name !== l.name ? t.flags |= 4194816 : oo(e, t), ut(e, t, l.children, n), t.child;
      case 29:
        throw t.pendingProps;
    }
    throw Error(c(156, t.tag));
  }
  function Wn(e) {
    e.flags |= 4;
  }
  function Zs(e, t, n, l, r) {
    var u;
    if ((u = (e.mode & 32) !== 0) && (u = n === null ? Pg(t, l) : Pg(t, l) && (l.src !== n.src || l.srcSet !== n.srcSet)), u) {
      if (e.flags |= 16777216, (r & 335544128) === r)
        if (e.stateNode.complete) e.flags |= 8192;
        else if (Xh()) e.flags |= 8192;
        else
          throw ha = zi, ds;
    } else e.flags &= -16777217;
  }
  function dh(e, t) {
    if (t.type !== "stylesheet" || (t.state.loading & 4) !== 0)
      e.flags &= -16777217;
    else if (e.flags |= 16777216, !Gg(t))
      if (Xh()) e.flags |= 8192;
      else
        throw ha = zi, ds;
  }
  function Ji(e, t) {
    t !== null && (e.flags |= 4), e.flags & 16384 && (t = e.tag !== 22 ? Pm() : 536870912, e.lanes |= t, so |= t);
  }
  function hr(e, t) {
    if (!Te)
      switch (e.tailMode) {
        case "visible":
          break;
        case "collapsed":
          for (var n = e.tail, l = null; n !== null; )
            n.alternate !== null && (l = n), n = n.sibling;
          l === null ? t || e.tail === null ? e.tail = null : e.tail.sibling = null : l.sibling = null;
          break;
        default:
          for (t = e.tail, n = null; t !== null; )
            t.alternate !== null && (n = t), t = t.sibling;
          n === null ? e.tail = null : n.sibling = null;
      }
  }
  function Qe(e) {
    var t = e.alternate !== null && e.alternate.child === e.child, n = 0, l = 0;
    if (t)
      for (var r = e.child; r !== null; )
        n |= r.lanes | r.childLanes, l |= r.subtreeFlags & 1206910976, l |= r.flags & 1206910976, r.return = e, r = r.sibling;
    else
      for (r = e.child; r !== null; )
        n |= r.lanes | r.childLanes, l |= r.subtreeFlags, l |= r.flags, r.return = e, r = r.sibling;
    return e.subtreeFlags |= l, e.childLanes = n, t;
  }
  function y1(e, t, n) {
    var l = t.pendingProps;
    switch (as(t), t.tag) {
      case 16:
      case 15:
      case 0:
      case 11:
      case 7:
      case 8:
      case 12:
      case 9:
      case 14:
        return Qe(t), null;
      case 1:
        return Qe(t), null;
      case 3:
        return n = t.stateNode, l = null, e !== null && (l = e.memoizedState.cache), t.memoizedState.cache !== l && (t.flags |= 2048), Zn(lt), La(), n.pendingContext && (n.context = n.pendingContext, n.pendingContext = null), (e === null || e.child === null) && (Ja(t) ? Wn(t) : e === null || e.memoizedState.isDehydrated && (t.flags & 256) === 0 || (t.flags |= 1024, rs())), Qe(t), null;
      case 26:
        var r = t.type, u = t.memoizedState;
        return e === null ? (Wn(t), u !== null ? (Qe(t), dh(t, u)) : (Qe(t), Zs(
          t,
          r,
          null,
          l,
          n
        ))) : u ? u !== e.memoizedState ? (Wn(t), Qe(t), dh(t, u)) : (Qe(t), t.flags &= -16777217) : (e = e.memoizedProps, e !== l && Wn(t), Qe(t), Zs(
          t,
          r,
          e,
          l,
          n
        )), null;
      case 27:
        if (li(t), n = fl.current, r = t.type, e !== null && t.stateNode != null)
          e.memoizedProps !== l && Wn(t);
        else {
          if (!l) {
            if (t.stateNode === null)
              throw Error(c(166));
            return Qe(t), t.subtreeFlags &= -33554433, null;
          }
          e = En.current, Ja(t) ? Yv(t) : (e = Dg(r, l, n), t.stateNode = e, Wn(t));
        }
        return Qe(t), t.subtreeFlags &= -33554433, null;
      case 5:
        if (li(t), r = t.type, e !== null && t.stateNode != null)
          e.memoizedProps !== l && Wn(t);
        else {
          if (!l) {
            if (t.stateNode === null)
              throw Error(c(166));
            return Qe(t), t.subtreeFlags &= -33554433, null;
          }
          if (u = En.current, Ja(t))
            Yv(t);
          else {
            var p = Or(
              fl.current
            );
            switch (u) {
              case 1:
                u = p.createElementNS(
                  "http://www.w3.org/2000/svg",
                  r
                );
                break;
              case 2:
                u = p.createElementNS(
                  "http://www.w3.org/1998/Math/MathML",
                  r
                );
                break;
              default:
                switch (r) {
                  case "svg":
                    u = p.createElementNS(
                      "http://www.w3.org/2000/svg",
                      r
                    );
                    break;
                  case "math":
                    u = p.createElementNS(
                      "http://www.w3.org/1998/Math/MathML",
                      r
                    );
                    break;
                  case "script":
                    u = p.createElement("div"), u.innerHTML = "<script><\/script>", u = u.removeChild(
                      u.firstChild
                    );
                    break;
                  case "select":
                    u = typeof l.is == "string" ? p.createElement("select", {
                      is: l.is
                    }) : p.createElement("select"), l.multiple ? u.multiple = !0 : l.size && (u.size = l.size);
                    break;
                  default:
                    u = typeof l.is == "string" ? p.createElement(r, { is: l.is }) : p.createElement(r);
                }
            }
            u[yt] = t, u[Ut] = l;
            e: for (p = t.child; p !== null; ) {
              if (p.tag === 5 || p.tag === 6)
                u.appendChild(p.stateNode);
              else if (p.tag !== 4 && p.tag !== 27 && p.child !== null) {
                p.child.return = p, p = p.child;
                continue;
              }
              if (p === t) break e;
              for (; p.sibling === null; ) {
                if (p.return === null || p.return === t)
                  break e;
                p = p.return;
              }
              p.sibling.return = p.return, p = p.sibling;
            }
            t.stateNode = u;
            e: switch (xt(u, r, l), r) {
              case "button":
              case "input":
              case "select":
              case "textarea":
                l = !!l.autoFocus;
                break e;
              case "img":
                l = !0;
                break e;
              default:
                l = !1;
            }
            l && Wn(t);
          }
        }
        return Qe(t), t.subtreeFlags &= -33554433, Zs(
          t,
          t.type,
          e === null ? null : e.memoizedProps,
          t.pendingProps,
          n
        ), null;
      case 6:
        if (e && t.stateNode != null)
          e.memoizedProps !== l && Wn(t);
        else {
          if (typeof l != "string" && t.stateNode === null)
            throw Error(c(166));
          if (e = fl.current, Ja(t)) {
            if (e = t.stateNode, n = t.memoizedProps, l = null, r = vt, r !== null)
              switch (r.tag) {
                case 27:
                case 5:
                  l = r.memoizedProps;
              }
            e[yt] = t, e = !!(e.nodeValue === n || l !== null && l.suppressHydrationWarning === !0 || fg(e.nodeValue, n)), e || yl(t, !0);
          } else
            e = Or(e).createTextNode(
              l
            ), e[yt] = t, t.stateNode = e;
        }
        return Qe(t), null;
      case 31:
        if (n = t.memoizedState, e === null || e.memoizedState !== null) {
          if (l = Ja(t), n !== null) {
            if (e === null) {
              if (!l) throw Error(c(318));
              if (e = t.memoizedState, e = e !== null ? e.dehydrated : null, !e) throw Error(c(557));
              e[yt] = t;
            } else
              ua(), (t.flags & 128) === 0 && (t.memoizedState = null), t.flags |= 4;
            Qe(t), e = !1;
          } else
            n = rs(), e !== null && e.memoizedState !== null && (e.memoizedState.hydrationErrors = n), e = !0;
          if (!e)
            return t.flags & 256 ? (Kt(t), t) : (Kt(t), null);
          if ((t.flags & 128) !== 0)
            throw Error(c(558));
        }
        return Qe(t), null;
      case 13:
        if (l = t.memoizedState, e === null || e.memoizedState !== null && e.memoizedState.dehydrated !== null) {
          if (r = Ja(t), l !== null && l.dehydrated !== null) {
            if (e === null) {
              if (!r) throw Error(c(318));
              if (r = t.memoizedState, r = r !== null ? r.dehydrated : null, !r) throw Error(c(317));
              r[yt] = t;
            } else
              ua(), (t.flags & 128) === 0 && (t.memoizedState = null), t.flags |= 4;
            Qe(t), r = !1;
          } else
            r = rs(), e !== null && e.memoizedState !== null && (e.memoizedState.hydrationErrors = r), r = !0;
          if (!r)
            return t.flags & 256 ? (Kt(t), t) : (Kt(t), null);
        }
        return Kt(t), (t.flags & 128) !== 0 ? (t.lanes = n, t) : (n = l !== null, e = e !== null && e.memoizedState !== null, n && (l = t.child, r = null, l.alternate !== null && l.alternate.memoizedState !== null && l.alternate.memoizedState.cachePool !== null && (r = l.alternate.memoizedState.cachePool.pool), u = null, l.memoizedState !== null && l.memoizedState.cachePool !== null && (u = l.memoizedState.cachePool.pool), u !== r && (l.flags |= 2048)), n !== e && n && (t.child.flags |= 8192), Ji(t, t.updateQueue), Qe(t), null);
      case 4:
        return La(), e === null && Mf(t.stateNode.containerInfo), t.flags |= 67108864, Qe(t), null;
      case 10:
        return Zn(t.type), Qe(t), null;
      case 19:
        if (Ss(t), l = t.memoizedState, l === null) return Qe(t), null;
        if (r = (t.flags & 128) !== 0, u = l.rendering, u === null)
          if (r) hr(l, !1);
          else {
            if (et !== 0 || e !== null && (e.flags & 128) !== 0)
              for (e = t.child; e !== null; ) {
                if (u = Hi(e), u !== null) {
                  for (t.flags |= 128, hr(l, !1), e = u.updateQueue, t.updateQueue = e, Ji(t, e), t.subtreeFlags = 0, e = n, n = t.child; n !== null; )
                    kv(n, e), n = n.sibling;
                  return fr(
                    t,
                    Et.current & 1 | 2
                  ), Te && Kn(t, l.treeForkCount), t.child;
                }
                e = e.sibling;
              }
            l.tail !== null && It() > sc && (t.flags |= 128, r = !0, hr(l, !1), t.lanes = 4194304);
          }
        else {
          if (!r)
            if (e = Hi(u), e !== null) {
              if (t.flags |= 128, r = !0, e = e.updateQueue, t.updateQueue = e, Ji(t, e), hr(l, !0), l.tail === null && l.tailMode !== "collapsed" && l.tailMode !== "visible" && !u.alternate && !Te)
                return Qe(t), null;
            } else
              2 * It() - l.renderingStartTime > sc && n !== 536870912 && (t.flags |= 128, r = !0, hr(l, !1), t.lanes = 4194304);
          l.isBackwards ? (u.sibling = t.child, t.child = u) : (e = l.last, e !== null ? e.sibling = u : t.child = u, l.last = u);
        }
        if (l.tail !== null) {
          e = l.tail;
          e: {
            for (n = e; n !== null; ) {
              if (n.alternate !== null) {
                n = !1;
                break e;
              }
              n = n.sibling;
            }
            n = !0;
          }
          return l.rendering = e, l.tail = e.sibling, l.renderingStartTime = It(), e.sibling = null, u = Et.current, u = r ? u & 1 | 2 : u & 1, l.tailMode === "visible" || l.tailMode === "collapsed" || !n || Te ? fr(t, u) : (n = u, Be(St, t), Be(Et, n), _t === null && (_t = t)), Te && Kn(t, l.treeForkCount), e;
        }
        return Qe(t), null;
      case 22:
      case 23:
        return Kt(t), ys(), l = t.memoizedState !== null, e !== null ? e.memoizedState !== null !== l && (t.flags |= 8192) : l && (t.flags |= 8192), l ? (n & 536870912) !== 0 && (t.flags & 128) === 0 && (Qe(t), t.subtreeFlags & 6 && (t.flags |= 8192)) : Qe(t), n = t.updateQueue, n !== null && Ji(t, n.retryQueue), n = null, e !== null && e.memoizedState !== null && e.memoizedState.cachePool !== null && (n = e.memoizedState.cachePool.pool), l = null, t.memoizedState !== null && t.memoizedState.cachePool !== null && (l = t.memoizedState.cachePool.pool), l !== n && (t.flags |= 2048), e !== null && tt(va), null;
      case 24:
        return n = null, e !== null && (n = e.memoizedState.cache), t.memoizedState.cache !== n && (t.flags |= 2048), Zn(lt), Qe(t), null;
      case 25:
        return null;
      case 30:
        return t.flags |= 33554432, Qe(t), null;
    }
    throw Error(c(156, t.tag));
  }
  function b1(e, t) {
    switch (as(t), t.tag) {
      case 1:
        return e = t.flags, e & 65536 ? (t.flags = e & -65537 | 128, t) : null;
      case 3:
        return Zn(lt), La(), e = t.flags, (e & 65536) !== 0 && (e & 128) === 0 ? (t.flags = e & -65537 | 128, t) : null;
      case 26:
      case 27:
      case 5:
        return li(t), null;
      case 31:
        if (t.memoizedState !== null) {
          if (Kt(t), t.alternate === null)
            throw Error(c(340));
          ua();
        }
        return e = t.flags, e & 65536 ? (t.flags = e & -65537 | 128, t) : null;
      case 13:
        if (Kt(t), e = t.memoizedState, e !== null && e.dehydrated !== null) {
          if (t.alternate === null)
            throw Error(c(340));
          ua();
        }
        return e = t.flags, e & 65536 ? (t.flags = e & -65537 | 128, t) : null;
      case 19:
        return Ss(t), e = t.flags, e & 65536 ? (t.flags = e & -65537 | 128, e = t.memoizedState, e !== null && (e.rendering = null, e.tail = null), t.flags |= 4, t) : null;
      case 4:
        return La(), null;
      case 10:
        return Zn(t.type), null;
      case 22:
      case 23:
        return Kt(t), ys(), e !== null && tt(va), e = t.flags, e & 65536 ? (t.flags = e & -65537 | 128, t) : null;
      case 24:
        return Zn(lt), null;
      case 25:
        return null;
      default:
        return null;
    }
  }
  function mh(e, t) {
    switch (as(t), t.tag) {
      case 3:
        Zn(lt), La();
        break;
      case 26:
      case 27:
      case 5:
        li(t);
        break;
      case 4:
        La();
        break;
      case 31:
        t.memoizedState !== null && Kt(t);
        break;
      case 13:
        Kt(t);
        break;
      case 19:
        Ss(t);
        break;
      case 10:
        Zn(t.type);
        break;
      case 22:
      case 23:
        Kt(t), ys(), e !== null && tt(va);
        break;
      case 24:
        Zn(lt);
    }
  }
  function gr(e, t) {
    try {
      var n = t.updateQueue, l = n !== null ? n.lastEffect : null;
      if (l !== null) {
        var r = l.next;
        n = r;
        do {
          if ((n.tag & e) === e) {
            l = void 0;
            var u = n.create, p = n.inst;
            l = u(), p.destroy = l;
          }
          n = n.next;
        } while (n !== r);
      }
    } catch (S) {
      Ie(t, t.return, S);
    }
  }
  function Ol(e, t, n) {
    try {
      var l = t.updateQueue, r = l !== null ? l.lastEffect : null;
      if (r !== null) {
        var u = r.next;
        l = u;
        do {
          if ((l.tag & e) === e) {
            var p = l.inst, S = p.destroy;
            if (S !== void 0) {
              p.destroy = void 0, r = t;
              var O = n, k = S;
              try {
                k();
              } catch (V) {
                Ie(
                  r,
                  O,
                  V
                );
              }
            }
          }
          l = l.next;
        } while (l !== u);
      }
    } catch (V) {
      Ie(t, t.return, V);
    }
  }
  function vh(e) {
    var t = e.updateQueue;
    if (t !== null) {
      var n = e.stateNode;
      try {
        lp(t, n);
      } catch (l) {
        Ie(e, e.return, l);
      }
    }
  }
  function ph(e, t, n) {
    n.props = ba(
      e.type,
      e.memoizedProps
    ), n.state = e.memoizedState;
    try {
      n.componentWillUnmount();
    } catch (l) {
      Ie(e, t, l);
    }
  }
  function Tn(e, t) {
    try {
      var n = e.ref;
      if (n !== null) {
        switch (e.tag) {
          case 26:
          case 27:
          case 5:
            var l = e.stateNode;
            break;
          case 30:
            var r = e.stateNode, u = Yn(e.memoizedProps, r);
            (r.ref === null || r.ref.name !== u) && (r.ref = Cg(u)), l = r.ref;
            break;
          case 7:
            if (e.stateNode === null) {
              var p = new Jt(e);
              h(
                e.child,
                !1,
                ux,
                p,
                void 0,
                void 0
              ), e.stateNode = p;
            }
            l = e.stateNode;
            break;
          default:
            l = e.stateNode;
        }
        typeof n == "function" ? e.refCleanup = n(l) : n.current = l;
      }
    } catch (S) {
      Ie(e, t, S);
    }
  }
  function Ct(e, t) {
    var n = e.ref, l = e.refCleanup;
    if (n !== null)
      if (typeof l == "function")
        try {
          l();
        } catch (r) {
          Ie(e, t, r);
        } finally {
          e.refCleanup = null, e = e.alternate, e != null && (e.refCleanup = null);
        }
      else if (typeof n == "function")
        try {
          n(null);
        } catch (r) {
          Ie(e, t, r);
        }
      else n.current = null;
  }
  function Wi(e, t) {
    if ((e.tag === 5 || e.tag === 27 || e.tag === 6) && e.alternate === null && t !== null)
      for (var n = 0; n < t.length; n++)
        Rg(
          e.stateNode,
          t[n]
        );
  }
  function hh(e) {
    for (var t = e.return; t !== null && ($s(t) && Rg(e.stateNode, t.stateNode), !Fs(t)); )
      t = t.return;
  }
  function yr(e) {
    for (var t = e.return; t !== null && ($s(t) && sx(e.stateNode, t.stateNode), !Fs(t)); )
      t = t.return;
  }
  function Fs(e) {
    return e.tag === 5 || e.tag === 3 || e.tag === 27;
  }
  function $s(e) {
    return e && e.tag === 7 && e.stateNode !== null;
  }
  function Js(e) {
    var t = e.type, n = e.memoizedProps, l = e.stateNode;
    try {
      e: switch (t) {
        case "button":
        case "input":
        case "select":
        case "textarea":
          n.autoFocus && l.focus();
          break e;
        case "img":
          n.src ? l.src = n.src : n.srcSet && (l.srcset = n.srcSet);
      }
    } catch (r) {
      Ie(e, e.return, r);
    }
  }
  function Ws(e, t, n) {
    try {
      var l = e.stateNode;
      q1(l, e.type, n, t), l[Ut] = t;
    } catch (r) {
      Ie(e, e.return, r);
    }
  }
  function gh(e) {
    return e.tag === 5 || e.tag === 3 || e.tag === 26 || e.tag === 27 && Ul(e.type) || e.tag === 4;
  }
  function ef(e) {
    e: for (; ; ) {
      for (; e.sibling === null; ) {
        if (e.return === null || gh(e.return)) return null;
        e = e.return;
      }
      for (e.sibling.return = e.return, e = e.sibling; e.tag !== 5 && e.tag !== 6 && e.tag !== 18; ) {
        if (e.tag === 27 && Ul(e.type) || e.flags & 2 || e.child === null || e.tag === 4) continue e;
        e.child.return = e, e = e.child;
      }
      if (!(e.flags & 2)) return e.stateNode;
    }
  }
  function tf(e, t, n, l) {
    var r = e.tag;
    if (r === 5 || r === 6)
      r = e.stateNode, t ? (n.nodeType === 9 ? n.body : n.nodeName === "HTML" ? n.ownerDocument.body : n).insertBefore(r, t) : (t = n.nodeType === 9 ? n.body : n.nodeName === "HTML" ? n.ownerDocument.body : n, t.appendChild(r), n = n._reactRootContainer, n != null || t.onclick !== null || (t.onclick = Cn)), Wi(e, l), Ue = !0;
    else if (r !== 4 && (r === 27 && (Wi(e, l), l = null, Ul(e.type) && (n = e.stateNode, t = null)), e = e.child, e !== null))
      for (tf(
        e,
        t,
        n,
        l
      ), e = e.sibling; e !== null; )
        tf(
          e,
          t,
          n,
          l
        ), e = e.sibling;
  }
  function ec(e, t, n, l) {
    var r = e.tag;
    if (r === 5 || r === 6)
      r = e.stateNode, t ? n.insertBefore(r, t) : n.appendChild(r), Wi(e, l), Ue = !0;
    else if (r !== 4 && (r === 27 && (Wi(e, l), l = null, Ul(e.type) && (n = e.stateNode)), e = e.child, e !== null))
      for (ec(
        e,
        t,
        n,
        l
      ), e = e.sibling; e !== null; )
        ec(
          e,
          t,
          n,
          l
        ), e = e.sibling;
  }
  function yh(e) {
    var t = e.stateNode, n = e.memoizedProps;
    try {
      for (var l = e.type, r = t.attributes; r.length; )
        t.removeAttributeNode(r[0]);
      xt(t, l, n), t[yt] = e, t[Ut] = n;
    } catch (u) {
      Ie(e, e.return, u);
    }
  }
  var tc = !1, Qt = null;
  function bh(e) {
    (e.tag === 30 || (e.subtreeFlags & 33554432) !== 0) && (tc = !0);
  }
  var _n = null;
  function Sh() {
    var e = _n;
    return _n = null, e;
  }
  var Lt = 0;
  function ro(e, t, n, l, r) {
    return Lt = 0, Eh(
      e.child,
      t,
      n,
      l,
      r
    );
  }
  function Eh(e, t, n, l, r) {
    for (var u = !1; e !== null; ) {
      if (e.tag === 5) {
        var p = e.stateNode;
        if (l !== null) {
          var S = kf(p);
          l.push(S), S.view && (u = !0);
        } else
          u || kf(p).view && (u = !0);
        tc = !0, Sg(
          p,
          Lt === 0 ? t : t + "_" + Lt,
          n
        ), Lt++;
      } else (e.tag !== 22 || e.memoizedState === null) && (e.tag === 30 && r || Eh(
        e.child,
        t,
        n,
        l,
        r
      ) && (u = !0));
      e = e.sibling;
    }
    return u;
  }
  function On(e, t) {
    for (; e !== null; )
      e.tag === 5 ? Eg(e.stateNode, e.memoizedProps) : (e.tag !== 22 || e.memoizedState === null) && (e.tag === 30 && t || On(
        e.child,
        t
      )), e = e.sibling;
  }
  function nc(e) {
    if ((e.subtreeFlags & 18874368) !== 0)
      for (e = e.child; e !== null; ) {
        if ((e.tag !== 22 || e.memoizedState === null) && (nc(e), e.tag === 30 && (e.flags & 18874368) !== 0 && e.stateNode.paired)) {
          var t = e.memoizedProps;
          if (t.name == null || t.name === "auto")
            throw Error(c(544));
          var n = t.name;
          t = qn(t.default, t.share), t !== "none" && (ro(
            e,
            n,
            t,
            null,
            !1
          ) || On(e.child, !1));
        }
        e = e.sibling;
      }
  }
  function nf(e, t) {
    if (e.tag === 30) {
      var n = e.stateNode, l = e.memoizedProps, r = Yn(l, n), u = qn(
        l.default,
        n.paired ? l.share : l.enter
      );
      u !== "none" ? ro(e, r, u, null, !1) ? (nc(e), n.paired || t || po(e, l.onEnter)) : On(e.child, !1) : nc(e);
    } else if ((e.subtreeFlags & 33554432) !== 0)
      for (e = e.child; e !== null; )
        nf(e, t), e = e.sibling;
    else nc(e);
  }
  function lf(e) {
    if (Qt !== null && Qt.size !== 0) {
      var t = Qt;
      if ((e.subtreeFlags & 18874368) !== 0)
        for (e = e.child; e !== null; ) {
          if (e.tag !== 22 || e.memoizedState === null) {
            if (e.tag === 30 && (e.flags & 18874368) !== 0) {
              var n = e.memoizedProps, l = n.name;
              if (l != null && l !== "auto") {
                var r = t.get(l);
                if (r !== void 0) {
                  var u = qn(
                    n.default,
                    n.share
                  );
                  if (u !== "none" && (ro(
                    e,
                    l,
                    u,
                    null,
                    !1
                  ) ? (u = e.stateNode, r.paired = u, u.paired = r, po(e, n.onShare)) : On(e.child, !1)), t.delete(l), t.size === 0) break;
                }
              }
            }
            lf(e);
          }
          e = e.sibling;
        }
    }
  }
  function af(e) {
    if (e.tag === 30) {
      var t = e.memoizedProps, n = Yn(t, e.stateNode), l = Qt !== null ? Qt.get(n) : void 0, r = qn(
        t.default,
        l !== void 0 ? t.share : t.exit
      );
      r !== "none" && (ro(e, n, r, null, !1) ? l !== void 0 ? (r = e.stateNode, l.paired = r, r.paired = l, Qt.delete(n), po(e, t.onShare)) : po(e, t.onExit) : On(e.child, !1)), Qt !== null && lf(e);
    } else if ((e.subtreeFlags & 33554432) !== 0)
      for (e = e.child; e !== null; )
        af(e), e = e.sibling;
    else
      Qt !== null && lf(e);
  }
  function Ch(e) {
    for (e = e.child; e !== null; ) {
      if (e.tag === 30) {
        var t = e.memoizedProps, n = Yn(t, e.stateNode);
        t = qn(t.default, t.update), e.flags &= -5, t !== "none" && ro(
          e,
          n,
          t,
          e.memoizedState = [],
          !1
        );
      } else
        (e.subtreeFlags & 33554432) !== 0 && Ch(e);
      e = e.sibling;
    }
  }
  function of(e) {
    if ((e.subtreeFlags & 18874368) !== 0)
      for (e = e.child; e !== null; ) {
        if (e.tag !== 22 || e.memoizedState === null) {
          if (e.tag === 30 && (e.flags & 18874368) !== 0) {
            var t = e.stateNode;
            t.paired !== null && (t.paired = null, On(e.child, !1));
          }
          of(e);
        }
        e = e.sibling;
      }
  }
  function lc(e) {
    if (e.tag === 30)
      e.stateNode.paired = null, On(e.child, !1), of(e);
    else if ((e.subtreeFlags & 33554432) !== 0)
      for (e = e.child; e !== null; )
        lc(e), e = e.sibling;
    else of(e);
  }
  function xh(e) {
    for (e = e.child; e !== null; )
      e.tag === 30 ? On(e.child, !1) : (e.subtreeFlags & 33554432) !== 0 && xh(e), e = e.sibling;
  }
  function rf(e, t, n, l, r, u, p) {
    for (var S = !1; t !== null; ) {
      if (t.tag === 5) {
        var O = t.stateNode;
        if (u !== null && Lt < u.length) {
          var k = u[Lt], V = kf(O);
          (k.view || V.view) && (S = !0);
          var Q;
          if (Q = (e.flags & 4) === 0)
            if (V.clip) Q = !0;
            else {
              Q = k.rect;
              var j = V.rect;
              Q = Q.y !== j.y || Q.x !== j.x || Q.height !== j.height || Q.width !== j.width;
            }
          Q && (e.flags |= 4), V.abs ? V = !k.abs : (k = k.rect, V = V.rect, V = k.height !== V.height || k.width !== V.width), V && (e.flags |= 32);
        } else e.flags |= 32;
        (e.flags & 4) !== 0 && Sg(
          O,
          Lt === 0 ? n : n + "_" + Lt,
          r
        ), S && (e.flags & 4) !== 0 || (_n === null && (_n = []), _n.push(
          O,
          Lt === 0 ? l : l + "_" + Lt,
          t.memoizedProps
        )), Lt++;
      } else (t.tag !== 22 || t.memoizedState === null) && (t.tag === 30 && p ? e.flags |= t.flags & 32 : rf(
        e,
        t.child,
        n,
        l,
        r,
        u,
        p
      ) && (S = !0));
      t = t.sibling;
    }
    return S;
  }
  function wh(e, t) {
    for (e = e.child; e !== null; ) {
      if (e.tag === 30) {
        var n = e.memoizedProps, l = e.stateNode, r = Yn(n, l), u = qn(n.default, n.update), p;
        p = e.memoizedState, e.memoizedState = null, l = e;
        var S = e.child;
        Lt = 0, r = rf(
          l,
          S,
          r,
          r,
          u,
          p,
          !1
        ), (e.flags & 4) !== 0 && r && po(e, n.onUpdate);
      } else
        (e.subtreeFlags & 33554432) !== 0 && wh(e);
      e = e.sibling;
    }
  }
  var pt = !1, ke = !1, Rn = !1, cf = !1, Th = typeof WeakSet == "function" ? WeakSet : Set, ht = null, An = !1, br = !1, ac = !1, uf = !1;
  function S1(e, t, n) {
    if (e = e.containerInfo, Uf = To, e = Av(e), Qu(e)) {
      if ("selectionStart" in e)
        var l = {
          start: e.selectionStart,
          end: e.selectionEnd
        };
      else
        e: {
          l = (l = e.ownerDocument) && l.defaultView || window;
          var r = l.getSelection && l.getSelection();
          if (r && r.rangeCount !== 0) {
            l = r.anchorNode;
            var u = r.anchorOffset, p = r.focusNode;
            r = r.focusOffset;
            try {
              l.nodeType, p.nodeType;
            } catch {
              l = null;
              break e;
            }
            var S = 0, O = -1, k = -1, V = 0, Q = 0, j = e, I = null;
            t: for (; ; ) {
              for (var ue; j !== l || u !== 0 && j.nodeType !== 3 || (O = S + u), j !== p || r !== 0 && j.nodeType !== 3 || (k = S + r), j.nodeType === 3 && (S += j.nodeValue.length), (ue = j.firstChild) !== null; )
                I = j, j = ue;
              for (; ; ) {
                if (j === e) break t;
                if (I === l && ++V === u && (O = S), I === p && ++Q === r && (k = S), (ue = j.nextSibling) !== null) break;
                j = I, I = j.parentNode;
              }
              j = ue;
            }
            l = O === -1 || k === -1 ? null : { start: O, end: k };
          } else l = null;
        }
      l = l || { start: 0, end: 0 };
    } else l = null;
    for (jf = { focusedElem: e, selectionRange: l }, To = !1, n = (n & 335544064) === n, ht = t, t = n ? 9270 : 1024; ht !== null; ) {
      if (e = ht, n && (l = e.deletions, l !== null))
        for (u = 0; u < l.length; u++)
          n && af(l[u]);
      if (e.alternate === null && (e.flags & 2) !== 0)
        n && bh(e), oc(n);
      else {
        if (e.tag === 22) {
          if (l = e.alternate, e.memoizedState !== null) {
            l !== null && l.memoizedState === null && n && af(l), oc(n);
            continue;
          } else if (l !== null && l.memoizedState !== null) {
            n && bh(e), oc(n);
            continue;
          }
        }
        l = e.child, (e.subtreeFlags & t) !== 0 && l !== null ? (l.return = e, ht = l) : (n && Ch(e), oc(n));
      }
    }
    Qt = null;
  }
  function oc(e) {
    for (; ht !== null; ) {
      var t = ht, n = e, l = t.alternate, r = t.flags;
      switch (t.tag) {
        case 0:
        case 11:
        case 15:
          break;
        case 1:
          if ((r & 1024) !== 0 && l !== null) {
            n = void 0, r = l.memoizedProps, l = l.memoizedState;
            var u = t.stateNode;
            try {
              var p = ba(
                t.type,
                r
              );
              n = u.getSnapshotBeforeUpdate(
                p,
                l
              ), u.__reactInternalSnapshotBeforeUpdate = n;
            } catch (S) {
              Ie(t, t.return, S);
            }
          }
          break;
        case 3:
          if ((r & 1024) !== 0) {
            if (l = t.stateNode.containerInfo, n = l.nodeType, n === 9)
              If(l);
            else if (n === 1)
              switch (l.nodeName) {
                case "HEAD":
                case "HTML":
                case "BODY":
                  If(l);
                  break;
                default:
                  l.textContent = "";
              }
          }
          break;
        case 5:
        case 26:
        case 27:
        case 6:
        case 4:
        case 17:
          break;
        case 30:
          n && l !== null && (n = Yn(
            l.memoizedProps,
            l.stateNode
          ), r = t.memoizedProps, r = qn(r.default, r.update), r !== "none" && ro(
            l,
            n,
            r,
            l.memoizedState = [],
            !0
          ));
          break;
        default:
          if ((r & 1024) !== 0) throw Error(c(163));
      }
      if (l = t.sibling, l !== null) {
        l.return = t.return, ht = l;
        break;
      }
      ht = t.return;
    }
  }
  function _h(e, t, n) {
    var l = n.flags;
    switch (n.tag) {
      case 0:
      case 11:
      case 15:
        Nn(e, n), l & 4 && gr(5, n);
        break;
      case 1:
        if (Nn(e, n), l & 4)
          if (e = n.stateNode, t === null)
            try {
              e.componentDidMount();
            } catch (p) {
              Ie(n, n.return, p);
            }
          else {
            var r = ba(
              n.type,
              t.memoizedProps
            );
            t = t.memoizedState;
            try {
              e.componentDidUpdate(
                r,
                t,
                e.__reactInternalSnapshotBeforeUpdate
              );
            } catch (p) {
              Ie(
                n,
                n.return,
                p
              );
            }
          }
        l & 64 && vh(n), l & 512 && Tn(n, n.return);
        break;
      case 3:
        if (Nn(e, n), l & 64 && (e = n.updateQueue, e !== null)) {
          if (t = null, n.child !== null)
            switch (n.child.tag) {
              case 27:
              case 5:
                t = n.child.stateNode;
                break;
              case 1:
                t = n.child.stateNode;
            }
          try {
            lp(e, t);
          } catch (p) {
            Ie(n, n.return, p);
          }
        }
        break;
      case 27:
        t === null && l & 4 && yh(n);
      case 26:
      case 5:
        Nn(e, n), t === null && l & 4 && Js(n), l & 512 && Tn(n, n.return);
        break;
      case 12:
        Nn(e, n);
        break;
      case 31:
        Nn(e, n), l & 4 && Nh(e, n);
        break;
      case 13:
        Nn(e, n), l & 4 && Mh(e, n), l & 64 && (e = n.memoizedState, e !== null && (e = e.dehydrated, e !== null && (n = D1.bind(
          null,
          n
        ), mx(e, n))));
        break;
      case 22:
        if (l = n.memoizedState !== null || pt, !l) {
          var u = t !== null && t.memoizedState !== null || ke;
          t = pt, r = ke, pt = l, (ke = u) && !r ? (l = 2, (n.subtreeFlags & 8772) !== 0 && (l |= 1), hn(
            e,
            n,
            l
          )) : Nn(e, n), pt = t, ke = r;
        }
        break;
      case 30:
        Nn(e, n), l & 512 && Tn(n, n.return);
        break;
      case 7:
        l & 512 && Tn(n, n.return);
      default:
        Nn(e, n);
    }
  }
  function sf(e, t) {
    for (e = e.child; e !== null; )
      Oh(e, t), e = e.sibling;
  }
  function Oh(e, t) {
    switch (e.tag) {
      case 5:
      case 26:
        try {
          var n = e.stateNode;
          if (t) {
            var l = n.style;
            typeof l.setProperty == "function" ? l.setProperty("display", "none", "important") : l.display = "none";
          } else {
            var r = e.stateNode, u = e.memoizedProps.style, p = u != null && u.hasOwnProperty("display") ? u.display : null;
            r.style.display = p == null || typeof p == "boolean" ? "" : ("" + p).trim();
          }
        } catch (O) {
          Ie(e, e.return, O);
        }
        ff(e, t);
        break;
      case 6:
        try {
          e.stateNode.nodeValue = t ? "" : e.memoizedProps, Ue = !0;
        } catch (O) {
          Ie(e, e.return, O);
        }
        break;
      case 18:
        try {
          var S = e.stateNode;
          t ? bg(S, !0) : bg(e.stateNode, !1);
        } catch (O) {
          Ie(e, e.return, O);
        }
        break;
      case 22:
      case 23:
        e.memoizedState === null && sf(e, t);
        break;
      default:
        sf(e, t);
    }
  }
  function ff(e, t) {
    if (e.subtreeFlags & 67108864)
      for (e = e.child; e !== null; ) {
        e: {
          var n = e, l = t;
          switch (n.tag) {
            case 4:
              Oh(n, l);
              break e;
            case 22:
              n.memoizedState === null && ff(n, l);
              break e;
            default:
              ff(n, l);
          }
        }
        e = e.sibling;
      }
  }
  function Rh(e) {
    var t = e.alternate;
    t !== null && (e.alternate = null, Rh(t)), e.child = null, e.deletions = null, e.sibling = null, e.tag === 5 && (t = e.stateNode, t !== null && si(t)), e.stateNode = null, e.return = null, e.dependencies = null, e.memoizedProps = null, e.memoizedState = null, e.pendingProps = null, e.stateNode = null, e.updateQueue = null;
  }
  var Fe = null, Ht = !1;
  function vn(e, t, n) {
    for (n = n.child; n !== null; )
      Ah(e, t, n), n = n.sibling;
  }
  function Ah(e, t, n) {
    if (Vt && typeof Vt.onCommitFiberUnmount == "function")
      try {
        Vt.onCommitFiberUnmount(Io, n);
      } catch {
      }
    switch (n.tag) {
      case 26:
        ke || Ct(n, t), vn(
          e,
          t,
          n
        ), n.memoizedState ? n.memoizedState.count-- : n.stateNode && !ke && (n = n.stateNode, n.parentNode.removeChild(n));
        break;
      case 27:
        ke || Ct(n, t), yr(n);
        var l = Fe, r = Ht;
        Ul(n.type) && (Fe = n.stateNode, Ht = !1), vn(
          e,
          t,
          n
        ), zg(
          n.stateNode,
          n.type,
          n.memoizedProps
        ), Fe = l, Ht = r;
        break;
      case 5:
        ke || Ct(n, t), yr(n);
      case 6:
        if (n.tag === 6 && yr(n), l = Fe, r = Ht, Fe = null, vn(
          e,
          t,
          n
        ), Fe = l, Ht = r, Fe !== null)
          if (Ht)
            try {
              (Fe.nodeType === 9 ? Fe.body : Fe.nodeName === "HTML" ? Fe.ownerDocument.body : Fe).removeChild(n.stateNode), Ue = !0;
            } catch (u) {
              Ie(
                n,
                t,
                u
              );
            }
          else
            try {
              Fe.removeChild(n.stateNode), Ue = !0;
            } catch (u) {
              Ie(
                n,
                t,
                u
              );
            }
        break;
      case 18:
        Fe !== null && (Ht ? (e = Fe, yg(
          e.nodeType === 9 ? e.body : e.nodeName === "HTML" ? e.ownerDocument.body : e,
          n.stateNode
        ), _o(e)) : yg(Fe, n.stateNode));
        break;
      case 4:
        l = Fe, r = Ht, Fe = n.stateNode.containerInfo, Ht = !0, vn(
          e,
          t,
          n
        ), Fe = l, Ht = r;
        break;
      case 0:
      case 11:
      case 14:
      case 15:
        Ol(2, n, t), ke || Ol(4, n, t), vn(
          e,
          t,
          n
        );
        break;
      case 1:
        ke || (Ct(n, t), l = n.stateNode, typeof l.componentWillUnmount == "function" && ph(
          n,
          t,
          l
        )), vn(
          e,
          t,
          n
        );
        break;
      case 21:
        vn(
          e,
          t,
          n
        );
        break;
      case 22:
        ke = (l = ke) || n.memoizedState !== null, vn(
          e,
          t,
          n
        ), ke = l;
        break;
      case 30:
        Ct(n, t), vn(
          e,
          t,
          n
        );
        break;
      case 7:
        ke || Ct(n, t), vn(
          e,
          t,
          n
        );
        break;
      default:
        vn(
          e,
          t,
          n
        );
    }
  }
  function Nh(e, t) {
    if (t.memoizedState === null && (e = t.alternate, e !== null && (e = e.memoizedState, e !== null))) {
      e = e.dehydrated;
      try {
        _o(e);
      } catch (n) {
        Ie(t, t.return, n);
      }
    }
  }
  function Mh(e, t) {
    if (t.memoizedState === null && (e = t.alternate, e !== null && (e = e.memoizedState, e !== null && (e = e.dehydrated, e !== null))))
      try {
        _o(e);
      } catch (n) {
        Ie(t, t.return, n);
      }
  }
  function E1(e) {
    switch (e.tag) {
      case 31:
      case 13:
      case 19:
        var t = e.stateNode;
        return t === null && (t = e.stateNode = new Th()), t;
      case 22:
        return e = e.stateNode, t = e._retryCache, t === null && (t = e._retryCache = new Th()), t;
      default:
        throw Error(c(435, e.tag));
    }
  }
  function rc(e, t) {
    var n = E1(e);
    t.forEach(function(l) {
      if (!n.has(l)) {
        n.add(l);
        var r = z1.bind(null, e, l);
        l.then(r, r);
      }
    });
  }
  function At(e, t, n) {
    var l = t.deletions;
    if (l !== null)
      for (var r = 0; r < l.length; r++) {
        var u = l[r], p = e, S = t, O = S;
        e: for (; O !== null; ) {
          switch (O.tag) {
            case 27:
              if (Ul(O.type)) {
                Fe = O.stateNode, Ht = !1;
                break e;
              }
              break;
            case 5:
              Fe = O.stateNode, Ht = !1;
              break e;
            case 3:
            case 4:
              Fe = O.stateNode.containerInfo, Ht = !0;
              break e;
          }
          O = O.return;
        }
        if (Fe === null) throw Error(c(160));
        Ah(p, S, u), Fe = null, Ht = !1, p = u.alternate, p !== null && (p.return = null), u.return = null;
      }
    if (t.subtreeFlags & 13886)
      for (t = t.child; t !== null; )
        Dh(t, e, n), t = t.sibling;
  }
  var pn = null;
  function Dh(e, t, n) {
    var l = e.alternate, r = e.flags;
    switch (e.tag) {
      case 0:
      case 11:
      case 14:
      case 15:
        if (r & 4 && (l = e.updateQueue, l = l !== null ? l.events : null, l !== null))
          for (var u = 0; u < l.length; u++) {
            var p = l[u];
            p.ref.impl = p.nextImpl;
          }
        At(t, e, n), Nt(e), r & 4 && (Ol(3, e, e.return), gr(3, e), Ol(5, e, e.return));
        break;
      case 1:
        At(t, e, n), Nt(e), r & 512 && (ke || l === null || Ct(l, l.return)), r & 64 && pt && (e = e.updateQueue, e !== null && (t = e.callbacks, t !== null && (n = e.shared.hiddenCallbacks, e.shared.hiddenCallbacks = n === null ? t : n.concat(t))));
        break;
      case 26:
        if (u = pn, At(t, e, n), Nt(e), r & 512 && (ke || l === null || Ct(l, l.return)), r & 4)
          if (r = l !== null ? l.memoizedState : null, n = e.memoizedState, l === null)
            if (n === null)
              if (e.stateNode === null)
                if (pt)
                  e.stateNode = pg(
                    e.type,
                    e.memoizedProps,
                    t.containerInfo,
                    e
                  );
                else {
                  e: {
                    t = e.type, n = e.memoizedProps, r = u.ownerDocument || u;
                    t: switch (t) {
                      case "title":
                        l = r.getElementsByTagName("title")[0], (!l || l[qo] || l[yt] || l.namespaceURI === "http://www.w3.org/2000/svg" || l.hasAttribute("itemprop")) && (l = r.createElement(t), r.head.insertBefore(
                          l,
                          r.querySelector("head > title")
                        )), xt(l, t, n), l[yt] = e, mt(l), t = l;
                        break e;
                      case "link":
                        if (u = kg(
                          "link",
                          "href",
                          r
                        ).get(t + (n.href || ""))) {
                          for (p = 0; p < u.length; p++)
                            if (l = u[p], l.getAttribute("href") === (n.href == null || n.href === "" ? null : n.href) && l.getAttribute("rel") === (n.rel == null ? null : n.rel) && l.getAttribute("title") === (n.title == null ? null : n.title) && l.getAttribute("crossorigin") === (n.crossOrigin == null ? null : n.crossOrigin)) {
                              u.splice(p, 1);
                              break t;
                            }
                        }
                        l = r.createElement(t), xt(l, t, n), r.head.appendChild(l);
                        break;
                      case "meta":
                        if (u = kg(
                          "meta",
                          "content",
                          r
                        ).get(t + (n.content || ""))) {
                          for (p = 0; p < u.length; p++)
                            if (l = u[p], l.getAttribute("content") === (n.content == null ? null : "" + n.content) && l.getAttribute("name") === (n.name == null ? null : n.name) && l.getAttribute("property") === (n.property == null ? null : n.property) && l.getAttribute("http-equiv") === (n.httpEquiv == null ? null : n.httpEquiv) && l.getAttribute("charset") === (n.charSet == null ? null : n.charSet)) {
                              u.splice(p, 1);
                              break t;
                            }
                        }
                        l = r.createElement(t), xt(l, t, n), r.head.appendChild(l);
                        break;
                      default:
                        throw Error(c(468, t));
                    }
                    l[yt] = e, mt(l), t = l;
                  }
                  e.stateNode = t;
                }
              else
                pt || Zf(u, e.type, e.stateNode);
            else
              e.stateNode = Bg(
                u,
                n,
                e.memoizedProps
              );
          else
            r !== n ? (r === null ? (t = l.stateNode, t === null || ke || t.parentNode.removeChild(t)) : r.count--, n === null ? pt || Zf(u, e.type, e.stateNode) : Bg(u, n, e.memoizedProps)) : n === null && e.stateNode !== null && Ws(
              e,
              e.memoizedProps,
              l.memoizedProps
            );
        break;
      case 27:
        At(t, e, n), Nt(e), r & 512 && (ke || l === null || Ct(l, l.return)), l !== null && r & 4 && Ws(
          e,
          e.memoizedProps,
          l.memoizedProps
        );
        break;
      case 5:
        if (u = Rn, Rn = !1, At(t, e, n), Rn = u, Nt(e), r & 512 && (ke || l === null || Ct(l, l.return)), e.flags & 32) {
          t = e.stateNode;
          try {
            Ia(t, ""), Ue = !0;
          } catch (V) {
            Ie(e, e.return, V);
          }
        }
        r & 4 && e.stateNode != null && (t = e.memoizedProps, Ws(
          e,
          t,
          l !== null ? l.memoizedProps : t
        )), r & 1024 && (cf = !0);
        break;
      case 6:
        if (At(t, e, n), Nt(e), r & 4) {
          if (e.stateNode === null)
            throw Error(c(162));
          t = e.memoizedProps, n = e.stateNode;
          try {
            n.nodeValue = t, Ue = !0;
          } catch (V) {
            Ie(e, e.return, V);
          }
        }
        break;
      case 3:
        if (Ue = !1, Ec = null, u = pn, pn = Rr(t.containerInfo), At(t, e, n), pn = u, Nt(e), r & 4 && l !== null && l.memoizedState.isDehydrated)
          try {
            _o(t.containerInfo);
          } catch (V) {
            Ie(e, e.return, V);
          }
        cf && (cf = !1, zh(e)), Ue = !1;
        break;
      case 4:
        r = Rn, Rn = pt, l = Wm(), u = pn, pn = Rr(
          e.stateNode.containerInfo
        ), At(t, e, n), Nt(e), pn = u, Ue && br && (ac = !0), Ue = l, Rn = r;
        break;
      case 12:
        At(t, e, n), Nt(e);
        break;
      case 31:
        At(t, e, n), Nt(e), r & 4 && (t = e.updateQueue, t !== null && (e.updateQueue = null, rc(e, t)));
        break;
      case 13:
        At(t, e, n), Nt(e), e.child.flags & 8192 && e.memoizedState !== null != (l !== null && l.memoizedState !== null) && (uc = It()), r & 4 && (t = e.updateQueue, t !== null && (e.updateQueue = null, rc(e, t)));
        break;
      case 22:
        u = e.memoizedState !== null, p = l !== null && l.memoizedState !== null;
        var S = pt, O = ke, k = Rn;
        pt = S || u, Rn = k || u, ke = O || p, At(t, e, n), ke = O, Rn = k, pt = S, Nt(e), r & 8192 && (t = e.stateNode, t._visibility = u ? t._visibility & -2 : t._visibility | 1, !u || l === null || p || pt || ke || (t = p || ke, n = pt, l = ke, pt = u || pt, ke = t, Rl(e, 2), pt = n, ke = l), !u && Rn || sf(e, u)), r & 4 && (t = e.updateQueue, t !== null && (n = t.retryQueue, n !== null && (t.retryQueue = null, rc(e, n))));
        break;
      case 19:
        At(t, e, n), Nt(e), r & 4 && (t = e.updateQueue, t !== null && (e.updateQueue = null, rc(e, t)));
        break;
      case 30:
        r & 512 && (ke || l === null || Ct(l, l.return)), r = Wm(), u = br, p = (n & 335544064) === n, S = e.memoizedProps, br = p && qn(
          S.default,
          S.update
        ) !== "none", At(t, e, n), Nt(e), p && l !== null && Ue && (e.flags |= 4), br = u, Ue = r;
        break;
      case 21:
        break;
      case 7:
        r & 512 && (ke || l === null || Ct(l, l.return)), l && l.stateNode !== null && (l.stateNode._fragmentFiber = e);
      default:
        At(t, e, n), Nt(e);
    }
  }
  function Nt(e) {
    var t = e.flags;
    if (t & 2) {
      try {
        for (var n, l = e.return; l !== null; ) {
          if (gh(l)) {
            n = l;
            break;
          }
          l = l.return;
        }
        l = null;
        for (var r = e.return; r !== null; ) {
          if ($s(r)) {
            var u = r.stateNode;
            l === null ? l = [u] : l.push(u);
          }
          if (Fs(r)) break;
          r = r.return;
        }
        var p = l;
        if (n == null) throw Error(c(160));
        switch (n.tag) {
          case 27:
            var S = n.stateNode, O = ef(e);
            ec(
              e,
              O,
              S,
              p
            );
            break;
          case 5:
            var k = n.stateNode;
            n.flags & 32 && (Ia(k, ""), n.flags &= -33);
            var V = ef(e);
            ec(
              e,
              V,
              k,
              p
            );
            break;
          case 3:
          case 4:
            var Q = n.stateNode.containerInfo, j = ef(e);
            tf(
              e,
              j,
              Q,
              p
            );
            break;
          default:
            throw Error(c(161));
        }
      } catch (I) {
        Ie(e, e.return, I);
      }
      e.flags &= -3;
    }
    t & 4096 && (e.flags &= -4097);
  }
  function zh(e) {
    if (e.subtreeFlags & 1024)
      for (e = e.child; e !== null; ) {
        var t = e;
        zh(t), t.tag === 5 && t.flags & 1024 && (t = t.stateNode, To = !0, t.reset(), To = !1), e = e.sibling;
      }
  }
  function io(e, t) {
    if (t.subtreeFlags & 9270)
      for (t = t.child; t !== null; )
        Uh(t, e), t = t.sibling;
    else wh(t);
  }
  function Uh(e, t) {
    var n = e.alternate;
    if (n === null) nf(e, !1);
    else
      switch (e.tag) {
        case 3:
          if (uf = An = !1, Sh(), io(t, e), !An && !ac) {
            if (e = _n, e !== null)
              for (var l = 0; l < e.length; l += 3) {
                n = e[l];
                var r = e[l + 1];
                Eg(n, e[l + 2]), n = n.ownerDocument.documentElement, n !== null && n.animate(
                  { opacity: [0, 0], pointerEvents: ["none", "none"] },
                  {
                    duration: 0,
                    fill: "forwards",
                    pseudoElement: "::view-transition-group(" + r + ")"
                  }
                );
              }
            e = t.containerInfo, e = e.nodeType === 9 ? e.documentElement : e.ownerDocument.documentElement, e !== null && e.style.viewTransitionName === "" && (e.style.viewTransitionName = "none", e.animate(
              { opacity: [0, 0], pointerEvents: ["none", "none"] },
              {
                duration: 0,
                fill: "forwards",
                pseudoElement: "::view-transition-group(root)"
              }
            ), e.animate(
              { width: [0, 0], height: [0, 0] },
              {
                duration: 0,
                fill: "forwards",
                pseudoElement: "::view-transition"
              }
            )), uf = !0;
          }
          _n = null;
          break;
        case 5:
          io(t, e);
          break;
        case 4:
          l = An, An = !1, io(t, e), An && (ac = !0), An = l;
          break;
        case 22:
          e.memoizedState === null && (n.memoizedState !== null ? nf(e, !1) : io(t, e));
          break;
        case 30:
          l = An, r = Sh(), An = !1, io(t, e), An && (e.flags |= 4);
          var u = e.memoizedProps, p = e.stateNode;
          t = Yn(u, p), p = Yn(n.memoizedProps, p);
          var S = qn(u.default, u.update);
          S === "none" ? t = !1 : (u = n.memoizedState, n.memoizedState = null, n = e.child, Lt = 0, t = rf(
            e,
            n,
            t,
            p,
            S,
            u,
            !0
          ), Lt !== (u === null ? 0 : u.length) && (e.flags |= 32)), (e.flags & 4) !== 0 && t ? (po(
            e,
            e.memoizedProps.onUpdate
          ), _n = r) : r !== null && (r.push.apply(r, _n), _n = r), An = (e.flags & 32) !== 0 ? !0 : l;
          break;
        default:
          io(t, e);
      }
  }
  function Nn(e, t) {
    if (t.subtreeFlags & 8772)
      for (t = t.child; t !== null; )
        _h(e, t.alternate, t), t = t.sibling;
  }
  function Rl(e, t) {
    for (e = e.child; e !== null; ) {
      var n = e, l = t;
      switch (n.tag) {
        case 0:
        case 11:
        case 14:
        case 15:
          Ol(4, n, n.return), Rl(
            n,
            l
          );
          break;
        case 1:
          Ct(n, n.return);
          var r = n.stateNode;
          typeof r.componentWillUnmount == "function" && ph(
            n,
            n.return,
            r
          ), Rl(
            n,
            l
          );
          break;
        case 27:
          (l & 2) !== 0 && zg(
            n.stateNode,
            n.type,
            n.memoizedProps
          );
        case 5:
          Ct(n, n.return), n.tag !== 5 && n.tag !== 27 || yr(n), Rl(
            n,
            l
          );
          break;
        case 6:
          yr(n);
          break;
        case 26:
          Ct(n, n.return), r = n.stateNode, n.memoizedState !== null || r === null || ke || r.parentNode.removeChild(r), Rl(
            n,
            l
          );
          break;
        case 22:
          n.memoizedState === null && Rl(
            n,
            l
          );
          break;
        case 30:
          Ct(n, n.return), Rl(
            n,
            l
          );
          break;
        case 7:
          Ct(n, n.return);
        default:
          Rl(
            n,
            l
          );
      }
      e = e.sibling;
    }
  }
  function hn(e, t, n) {
    for (n = (t.subtreeFlags & 8772) !== 0 ? n : n & -2, t = t.child; t !== null; ) {
      var l = t.alternate, r = e, u = t, p = u.flags, S = (n & 1) !== 0;
      switch (u.tag) {
        case 0:
        case 11:
        case 15:
          hn(
            r,
            u,
            n
          ), gr(4, u);
          break;
        case 1:
          if (hn(
            r,
            u,
            n
          ), l = u, r = l.stateNode, typeof r.componentDidMount == "function")
            try {
              r.componentDidMount();
            } catch (V) {
              Ie(l, l.return, V);
            }
          if (l = u, r = l.updateQueue, r !== null) {
            var O = l.stateNode;
            try {
              var k = r.shared.hiddenCallbacks;
              if (k !== null)
                for (r.shared.hiddenCallbacks = null, r = 0; r < k.length; r++)
                  np(k[r], O);
            } catch (V) {
              Ie(l, l.return, V);
            }
          }
          S && p & 64 && vh(u), Tn(u, u.return);
          break;
        case 27:
          (n & 2) !== 0 && yh(u);
        case 5:
          u.tag !== 5 && u.tag !== 27 || hh(u), hn(
            r,
            u,
            n
          ), S && l === null && p & 4 && Js(u), Tn(u, u.return);
          break;
        case 6:
          hh(u);
          break;
        case 26:
          O = u.stateNode, u.memoizedState !== null || O === null || pt || Zf(
            Rr(O.ownerDocument),
            u.type,
            O
          ), hn(
            r,
            u,
            n
          ), S && l === null && p & 4 && Js(u), Tn(u, u.return);
          break;
        case 12:
          hn(
            r,
            u,
            n
          );
          break;
        case 31:
          hn(
            r,
            u,
            n
          ), S && p & 4 && Nh(r, u);
          break;
        case 13:
          hn(
            r,
            u,
            n
          ), S && p & 4 && Mh(r, u);
          break;
        case 22:
          u.memoizedState === null && hn(
            r,
            u,
            n
          ), Tn(u, u.return);
          break;
        case 30:
          hn(
            r,
            u,
            n
          ), Tn(u, u.return);
          break;
        case 7:
          Tn(u, u.return);
        default:
          hn(
            r,
            u,
            n
          );
      }
      t = t.sibling;
    }
  }
  function df(e, t) {
    var n = null;
    e !== null && e.memoizedState !== null && e.memoizedState.cachePool !== null && (n = e.memoizedState.cachePool.pool), e = null, t.memoizedState !== null && t.memoizedState.cachePool !== null && (e = t.memoizedState.cachePool.pool), e !== n && (e != null && e.refCount++, n != null && ar(n));
  }
  function mf(e, t) {
    e = null, t.alternate !== null && (e = t.alternate.memoizedState.cache), t = t.memoizedState.cache, t !== e && (t.refCount++, e != null && ar(e));
  }
  function cn(e, t, n, l) {
    var r = (n & 335544064) === n;
    if (t.subtreeFlags & (r ? 10262 : 10256))
      for (t = t.child; t !== null; )
        jh(
          e,
          t,
          n,
          l
        ), t = t.sibling;
    else r && xh(t);
  }
  function jh(e, t, n, l) {
    var r = (n & 335544064) === n;
    r && t.alternate === null && t.return !== null && t.return.alternate !== null && lc(t);
    var u = t.flags;
    switch (t.tag) {
      case 0:
      case 11:
      case 15:
        cn(
          e,
          t,
          n,
          l
        ), u & 2048 && gr(9, t);
        break;
      case 1:
        cn(
          e,
          t,
          n,
          l
        );
        break;
      case 3:
        cn(
          e,
          t,
          n,
          l
        ), r && uf && (e = e.containerInfo, e = e.nodeType === 9 ? e.body : e.nodeName === "HTML" ? e.ownerDocument.body : e, e.style.viewTransitionName === "root" && (e.style.viewTransitionName = ""), e = e.ownerDocument.documentElement, e !== null && e.style.viewTransitionName === "none" && (e.style.viewTransitionName = "")), u & 2048 && (u = null, t.alternate !== null && (u = t.alternate.memoizedState.cache), t = t.memoizedState.cache, t !== u && (t.refCount++, u != null && ar(u)));
        break;
      case 12:
        if (u & 2048) {
          cn(
            e,
            t,
            n,
            l
          ), u = t.stateNode;
          try {
            var p = t.memoizedProps, S = p.id, O = p.onPostCommit;
            typeof O == "function" && O(
              S,
              t.alternate === null ? "mount" : "update",
              u.passiveEffectDuration,
              -0
            );
          } catch (k) {
            Ie(t, t.return, k);
          }
        } else
          cn(
            e,
            t,
            n,
            l
          );
        break;
      case 31:
        cn(
          e,
          t,
          n,
          l
        );
        break;
      case 13:
        cn(
          e,
          t,
          n,
          l
        );
        break;
      case 23:
        break;
      case 22:
        p = t.stateNode, S = t.alternate, t.memoizedState !== null ? (r && S !== null && S.memoizedState === null && lc(S), p._visibility & 2 ? cn(
          e,
          t,
          n,
          l
        ) : Sr(
          e,
          t
        )) : (r && S !== null && S.memoizedState !== null && lc(t), p._visibility & 2 ? cn(
          e,
          t,
          n,
          l
        ) : (p._visibility |= 2, co(
          e,
          t,
          n,
          l,
          (t.subtreeFlags & 10256) !== 0 || !1
        ))), u & 2048 && df(S, t);
        break;
      case 24:
        cn(
          e,
          t,
          n,
          l
        ), u & 2048 && mf(t.alternate, t);
        break;
      case 30:
        r && (u = t.alternate, u !== null && (On(u.child, !0), On(t.child, !0))), cn(
          e,
          t,
          n,
          l
        );
        break;
      default:
        cn(
          e,
          t,
          n,
          l
        );
    }
  }
  function co(e, t, n, l, r) {
    for (r = r && ((t.subtreeFlags & 10256) !== 0 || !1), t = t.child; t !== null; ) {
      var u = e, p = t, S = n, O = l, k = p.flags;
      switch (p.tag) {
        case 0:
        case 11:
        case 15:
          co(
            u,
            p,
            S,
            O,
            r
          ), gr(8, p);
          break;
        case 23:
          break;
        case 22:
          var V = p.stateNode;
          p.memoizedState !== null ? V._visibility & 2 ? co(
            u,
            p,
            S,
            O,
            r
          ) : Sr(
            u,
            p
          ) : (V._visibility |= 2, co(
            u,
            p,
            S,
            O,
            r
          )), r && k & 2048 && df(
            p.alternate,
            p
          );
          break;
        case 24:
          co(
            u,
            p,
            S,
            O,
            r
          ), r && k & 2048 && mf(p.alternate, p);
          break;
        default:
          co(
            u,
            p,
            S,
            O,
            r
          );
      }
      t = t.sibling;
    }
  }
  function Sr(e, t) {
    if (t.subtreeFlags & 10256)
      for (t = t.child; t !== null; ) {
        var n = e, l = t, r = l.flags;
        switch (l.tag) {
          case 22:
            Sr(n, l), r & 2048 && df(
              l.alternate,
              l
            );
            break;
          case 24:
            Sr(n, l), r & 2048 && mf(l.alternate, l);
            break;
          default:
            Sr(n, l);
        }
        t = t.sibling;
      }
  }
  var Sa = 8192;
  function Ea(e, t, n) {
    if (e.subtreeFlags & Sa)
      for (e = e.child; e !== null; )
        Lh(
          e,
          t,
          n
        ), e = e.sibling;
  }
  function Lh(e, t, n) {
    switch (e.tag) {
      case 26:
        Ea(
          e,
          t,
          n
        ), e.flags & Sa && (e.memoizedState !== null ? Ox(
          n,
          pn,
          e.memoizedState,
          e.memoizedProps
        ) : (e = e.stateNode, (t & 335544128) === t && Vg(n, e)));
        break;
      case 5:
        Ea(
          e,
          t,
          n
        ), e.flags & Sa && (e = e.stateNode, (t & 335544128) === t && Vg(n, e));
        break;
      case 3:
      case 4:
        var l = pn;
        pn = Rr(e.stateNode.containerInfo), Ea(
          e,
          t,
          n
        ), pn = l;
        break;
      case 22:
        e.memoizedState === null && (l = e.alternate, l !== null && l.memoizedState !== null ? (l = Sa, Sa = 16777216, Ea(
          e,
          t,
          n
        ), Sa = l) : Ea(
          e,
          t,
          n
        ));
        break;
      case 30:
        if ((e.flags & Sa) !== 0 && (l = e.memoizedProps.name, l != null && l !== "auto")) {
          var r = e.stateNode;
          r.paired = null, Qt === null && (Qt = /* @__PURE__ */ new Map()), Qt.set(l, r);
        }
        Ea(
          e,
          t,
          n
        );
        break;
      default:
        Ea(
          e,
          t,
          n
        );
    }
  }
  function Hh(e) {
    var t = e.alternate;
    if (t !== null && (e = t.child, e !== null)) {
      t.child = null;
      do
        t = e.sibling, e.sibling = null, e = t;
      while (e !== null);
    }
  }
  function Er(e) {
    var t = e.deletions;
    if ((e.flags & 16) !== 0) {
      if (t !== null)
        for (var n = 0; n < t.length; n++) {
          var l = t[n];
          ht = l, kh(
            l,
            e
          );
        }
      Hh(e);
    }
    if (e.subtreeFlags & 10256)
      for (e = e.child; e !== null; )
        Bh(e), e = e.sibling;
  }
  function Bh(e) {
    switch (e.tag) {
      case 0:
      case 11:
      case 15:
        Er(e), e.flags & 2048 && Ol(9, e, e.return);
        break;
      case 3:
        Er(e);
        break;
      case 12:
        Er(e);
        break;
      case 22:
        var t = e.stateNode;
        e.memoizedState !== null && t._visibility & 2 && (e.return === null || e.return.tag !== 13) ? (t._visibility &= -3, ic(e)) : Er(e);
        break;
      default:
        Er(e);
    }
  }
  function ic(e) {
    var t = e.deletions;
    if ((e.flags & 16) !== 0) {
      if (t !== null)
        for (var n = 0; n < t.length; n++) {
          var l = t[n];
          ht = l, kh(
            l,
            e
          );
        }
      Hh(e);
    }
    for (e = e.child; e !== null; ) {
      switch (t = e, t.tag) {
        case 0:
        case 11:
        case 15:
          Ol(8, t, t.return), ic(t);
          break;
        case 22:
          n = t.stateNode, n._visibility & 2 && (n._visibility &= -3, ic(t));
          break;
        default:
          ic(t);
      }
      e = e.sibling;
    }
  }
  function kh(e, t) {
    for (; ht !== null; ) {
      var n = ht;
      switch (n.tag) {
        case 0:
        case 11:
        case 15:
          Ol(8, n, t);
          break;
        case 23:
        case 22:
          if (n.memoizedState !== null && n.memoizedState.cachePool !== null) {
            var l = n.memoizedState.cachePool.pool;
            l != null && l.refCount++;
          }
          break;
        case 24:
          ar(n.memoizedState.cache);
      }
      if (l = n.child, l !== null) l.return = n, ht = l;
      else
        e: for (n = e; ht !== null; ) {
          l = ht;
          var r = l.sibling, u = l.return;
          if (Rh(l), l === n) {
            ht = null;
            break e;
          }
          if (r !== null) {
            r.return = u, ht = r;
            break e;
          }
          ht = u;
        }
    }
  }
  var C1 = {
    getCacheForType: function(e) {
      var t = bt(lt), n = t.data.get(e);
      return n === void 0 && (n = e(), t.data.set(e, n)), n;
    },
    cacheSignal: function() {
      return bt(lt).controller.signal;
    }
  }, x1 = typeof WeakMap == "function" ? WeakMap : Map, He = 0, Xe = null, Oe = null, Ne = 0, Ge = 0, Zt = null, Al = !1, uo = !1, vf = !1, el = 0, et = 0, Nl = 0, Ca = 0, cc = 0, Ft = 0, so = 0, Cr = null, Bt = null, pf = !1, uc = 0, Ph = 0, sc = 1 / 0, fc = null, Ml = null, $e = 0, gn = null, xa = null, Mn = 0, hf = 0, gf = null, Gh = null, fo = null, mo = null, vo = null, xr = 0, dc = null;
  function $t() {
    return (He & 2) !== 0 && Ne !== 0 ? Ne & -Ne : ie.T !== null ? Of() : Ym();
  }
  function Ih() {
    if (Ft === 0)
      if ((Ne & 536870912) === 0 || Te) {
        var e = ri;
        ri <<= 1, (ri & 3932160) === 0 && (ri = 262144), Ft = e;
      } else Ft = 536870912;
    return e = St.current, e !== null && (e.flags |= 32), Ft;
  }
  function po(e, t) {
    if (t != null) {
      var n = e.stateNode, l = n.ref;
      l === null && (l = n.ref = Cg(
        Yn(e.memoizedProps, n)
      )), mo === null && (mo = []), mo.push(t.bind(null, l));
    }
  }
  function kt(e, t, n) {
    (e === Xe && (Ge === 2 || Ge === 9) || e.cancelPendingCommit !== null) && (ho(e, 0), Dl(
      e,
      Ne,
      Ft,
      !1
    )), Yo(e, n), ((He & 2) === 0 || e !== Xe) && (e === Xe && ((He & 2) === 0 && (Ca |= n), et === 4 && Dl(
      e,
      Ne,
      Ft,
      !1
    )), Dn(e));
  }
  function Vh(e, t, n) {
    if ((He & 6) !== 0) throw Error(c(327));
    var l = !n && (t & 127) === 0 && (t & e.expiredLanes) === 0 || Vo(e, t), r = l ? _1(e, t) : bf(e, t, !0), u = l;
    do {
      if (r === 0) {
        uo && !l && Dl(e, t, 0, !1);
        break;
      } else {
        if (n = e.current.alternate, u && !w1(n)) {
          r = bf(e, t, !1), u = !1;
          continue;
        }
        if (r === 2) {
          if (u = t, e.errorRecoveryDisabledLanes & u)
            var p = 0;
          else
            p = e.pendingLanes & -536870913, p = p !== 0 ? p : p & 536870912 ? 536870912 : 0;
          if (p !== 0) {
            t = p;
            e: {
              var S = e;
              r = Cr;
              var O = S.current.memoizedState.isDehydrated;
              if (O && (ho(S, p).flags |= 256), p = bf(
                S,
                p,
                !1
              ), p !== 2 && p !== 6) {
                if (vf && !O) {
                  S.errorRecoveryDisabledLanes |= u, Ca |= u, r = 4;
                  break e;
                }
                u = Bt, Bt = r, u !== null && (Bt === null ? Bt = u : Bt.push.apply(
                  Bt,
                  u
                ));
              }
              r = p;
            }
            if (u = !1, r !== 2) continue;
          }
        }
        if (r === 1) {
          ho(e, 0), Dl(e, t, 0, !0);
          break;
        }
        e: {
          switch (l = e, u = r, u) {
            case 0:
            case 1:
              throw Error(c(345));
            case 4:
              if ((t & 4194048) !== t && (t & 62914560) !== t)
                break;
            case 6:
              Dl(
                l,
                t,
                Ft,
                !Al
              );
              break e;
            case 2:
              Bt = null;
              break;
            case 3:
            case 5:
              break;
            default:
              throw Error(c(329));
          }
          if ((t & 62914560) === t && (r = uc + 300 - It(), 10 < r)) {
            if (Dl(
              l,
              t,
              Ft,
              !Al
            ), ci(l, 0, !0) !== 0) break e;
            Mn = t, l.timeoutHandle = Bf(
              Yh.bind(
                null,
                l,
                n,
                Bt,
                fc,
                pf,
                t,
                Ft,
                Ca,
                so,
                Al,
                u,
                "Throttled",
                -0,
                0
              ),
              r
            );
            break e;
          }
          Yh(
            l,
            n,
            Bt,
            fc,
            pf,
            t,
            Ft,
            Ca,
            so,
            Al,
            u,
            null,
            -0,
            0
          );
        }
      }
      break;
    } while (!0);
    Dn(e);
  }
  function Yh(e, t, n, l, r, u, p, S, O, k, V, Q, j, I) {
    e.timeoutHandle = -1;
    var ue = t.subtreeFlags, pe = (u & 335544064) === u;
    if (Q = null, (pe || ue & 8192 || (ue & 16785408) === 16785408) && (Q = {
      stylesheets: null,
      count: 0,
      imgCount: 0,
      imgBytes: 0,
      suspenseyImages: [],
      waitingForImages: !0,
      waitingForViewTransition: !1,
      unsuspend: Cn
    }, Qt = null, Lh(
      t,
      u,
      Q
    ), pe && (ue = Q, pe = e.containerInfo, pe = (pe.nodeType === 9 ? pe : pe.ownerDocument).__reactViewTransition, pe != null && (ue.count++, ue.waitingForViewTransition = !0, ue = Mr.bind(ue), pe.finished.then(ue, ue))), ue = (u & 62914560) === u ? uc - It() : (u & 4194048) === u ? Ph - It() : 0, ue = Rx(
      Q,
      ue
    ), ue !== null)) {
      Mn = u, e.cancelPendingCommit = ue(
        Jh.bind(
          null,
          e,
          t,
          u,
          n,
          l,
          r,
          p,
          S,
          O,
          k,
          V,
          Q,
          null,
          j,
          I
        )
      ), Dl(e, u, p, !k);
      return;
    }
    Jh(
      e,
      t,
      u,
      n,
      l,
      r,
      p,
      S,
      O,
      k,
      V,
      Q
    );
  }
  function w1(e) {
    for (var t = e; ; ) {
      var n = t.tag;
      if ((n === 0 || n === 11 || n === 15) && t.flags & 16384 && (n = t.updateQueue, n !== null && (n = n.stores, n !== null)))
        for (var l = 0; l < n.length; l++) {
          var r = n[l], u = r.getSnapshot;
          r = r.value;
          try {
            if (!Xt(u(), r)) return !1;
          } catch {
            return !1;
          }
        }
      if (n = t.child, t.subtreeFlags & 16384 && n !== null)
        n.return = t, t = n;
      else {
        if (t === e) break;
        for (; t.sibling === null; ) {
          if (t.return === null || t.return === e) return !0;
          t = t.return;
        }
        t.sibling.return = t.return, t = t.sibling;
      }
    }
    return !0;
  }
  function Dl(e, t, n, l) {
    t = km(e, t), t &= ~cc, t &= ~Ca, e.suspendedLanes |= t, e.pingedLanes &= ~t, l && (e.warmLanes |= t), l = e.expirationTimes;
    for (var r = t; 0 < r; ) {
      var u = 31 - Yt(r), p = 1 << u;
      l[u] = -1, r &= ~p;
    }
    n !== 0 && Gm(e, n, t);
  }
  function mc() {
    return (He & 6) === 0 ? (wr(0), !1) : !0;
  }
  function yf() {
    if (Oe !== null) {
      if (Ge === 0)
        var e = Oe.return;
      else
        e = Oe, Qn = sa = null, Ts(e), to = null, ir = 0, e = Oe;
      for (; e !== null; )
        mh(e.alternate, e), e = e.return;
      Oe = null;
    }
  }
  function ho(e, t) {
    var n = e.timeoutHandle;
    return n !== -1 && (e.timeoutHandle = -1, Q1(n)), n = e.cancelPendingCommit, n !== null && (e.cancelPendingCommit = null, n()), Mn = 0, yf(), Xe = e, Oe = n = Xn(e.current, null), Ne = t, Ge = 0, Zt = null, Al = !1, uo = Vo(e, t), vf = !1, so = Ft = cc = Ca = Nl = et = 0, Bt = Cr = null, pf = !1, el = km(e, t), Ei(), n;
  }
  function qh(e, t) {
    Ce = null, ie.H = Xi, t === eo || t === Di ? (t = Jv(), Ge = 3) : t === ds ? (t = Jv(), Ge = 4) : Ge = t === Ps ? 8 : t !== null && typeof t == "object" && typeof t.then == "function" ? 6 : 1, Zt = t, Oe === null && (et = 1, Ki(
      e,
      ln(t, e.current)
    ));
  }
  function Xh() {
    var e = St.current;
    return e === null ? !0 : (Ne & 4194048) === Ne ? _t === null : (Ne & 62914560) === Ne || (Ne & 536870912) !== 0 ? e === _t : !1;
  }
  function Kh() {
    var e = ie.H;
    return ie.H = Xi, e === null ? Xi : e;
  }
  function Qh() {
    var e = ie.A;
    return ie.A = C1, e;
  }
  function vc() {
    et = 4, Al || (Ne & 4194048) !== Ne && St.current !== null || (uo = !0), (Nl & 134217727) === 0 && (Ca & 134217727) === 0 || Xe === null || Dl(
      Xe,
      Ne,
      Ft,
      !1
    );
  }
  function bf(e, t, n) {
    var l = He;
    He |= 2;
    var r = Kh(), u = Qh();
    (Xe !== e || Ne !== t) && (fc = null, ho(e, t)), t = !1;
    var p = et;
    e: do
      try {
        if (Ge !== 0 && Oe !== null) {
          var S = Oe, O = Zt;
          switch (Ge) {
            case 8:
              yf(), p = 6;
              break e;
            case 3:
            case 2:
            case 9:
            case 6:
              St.current === null && (t = !0);
              var k = Ge;
              if (Ge = 0, Zt = null, go(e, S, O, k), n && uo) {
                p = 0;
                break e;
              }
              break;
            default:
              k = Ge, Ge = 0, Zt = null, go(e, S, O, k);
          }
        }
        T1(), p = et;
        break;
      } catch (V) {
        qh(e, V);
      }
    while (!0);
    return t && e.shellSuspendCounter++, Qn = sa = null, He = l, ie.H = r, ie.A = u, Oe === null && (Xe = null, Ne = 0, Ei()), p;
  }
  function T1() {
    for (; Oe !== null; ) Zh(Oe);
  }
  function _1(e, t) {
    var n = He;
    He |= 2;
    var l = Kh(), r = Qh();
    Xe !== e || Ne !== t ? (fc = null, sc = It() + 500, ho(e, t)) : uo = Vo(
      e,
      t
    );
    e: do
      try {
        if (Ge !== 0 && Oe !== null) {
          t = Oe;
          var u = Zt;
          t: switch (Ge) {
            case 1:
              Ge = 0, Zt = null, go(e, t, u, 1);
              break;
            case 2:
            case 9:
              if (Fv(u)) {
                Ge = 0, Zt = null, Fh(t);
                break;
              }
              t = function() {
                Ge !== 2 && Ge !== 9 || Xe !== e || (Ge = 7), Dn(e);
              }, u.then(t, t);
              break e;
            case 3:
              Ge = 7;
              break e;
            case 4:
              Ge = 5;
              break e;
            case 7:
              Fv(u) ? (Ge = 0, Zt = null, Fh(t)) : (Ge = 0, Zt = null, go(e, t, u, 7));
              break;
            case 5:
              var p = null;
              switch (Oe.tag) {
                case 26:
                  p = Oe.memoizedState;
                case 5:
                case 27:
                  var S = Oe;
                  if (p ? Gg(p) : S.stateNode.complete) {
                    Ge = 0, Zt = null;
                    var O = S.sibling;
                    if (O !== null) Oe = O;
                    else {
                      var k = S.return;
                      k !== null ? (Oe = k, pc(k)) : Oe = null;
                    }
                    break t;
                  }
              }
              Ge = 0, Zt = null, go(e, t, u, 5);
              break;
            case 6:
              Ge = 0, Zt = null, go(e, t, u, 6);
              break;
            case 8:
              yf(), et = 6;
              break e;
            default:
              throw Error(c(462));
          }
        }
        O1();
        break;
      } catch (V) {
        qh(e, V);
      }
    while (!0);
    return Qn = sa = null, ie.H = l, ie.A = r, He = n, Oe !== null ? 0 : (Xe = null, Ne = 0, Ei(), et);
  }
  function O1() {
    for (; Oe !== null && !YE(); )
      Zh(Oe);
  }
  function Zh(e) {
    var t = fh(e.alternate, e, el);
    e.memoizedProps = e.pendingProps, t === null ? pc(e) : Oe = t;
  }
  function Fh(e) {
    var t = e, n = t.alternate;
    switch (t.tag) {
      case 15:
      case 0:
        t = ah(
          n,
          t,
          t.pendingProps,
          t.type,
          void 0,
          Ne
        );
        break;
      case 11:
        t = ah(
          n,
          t,
          t.pendingProps,
          t.type.render,
          t.ref,
          Ne
        );
        break;
      case 5:
        Ts(t);
        var l = t;
        l === vt && (Te ? (Oi(l), l.tag === 5 && l.stateNode != null && (Ke = l.stateNode)) : (Oi(l), Te = !0));
      default:
        mh(n, t), t = Oe = kv(t, el), t = fh(n, t, el);
    }
    e.memoizedProps = e.pendingProps, t === null ? pc(e) : Oe = t;
  }
  function go(e, t, n, l) {
    Qn = sa = null, Ts(t), to = null, ir = 0;
    var r = t.return;
    try {
      if (v1(
        e,
        r,
        t,
        n,
        Ne
      )) {
        et = 1, Ki(
          e,
          ln(n, e.current)
        ), Oe = null;
        return;
      }
    } catch (u) {
      if (r !== null) throw Oe = r, u;
      et = 1, Ki(
        e,
        ln(n, e.current)
      ), Oe = null;
      return;
    }
    t.flags & 32768 ? (Te || l === 1 ? e = !0 : uo || (Ne & 536870912) !== 0 ? e = !1 : (Al = e = !0, (l === 2 || l === 9 || l === 3 || l === 6) && (l = St.current, l !== null && l.tag === 13 && (l.flags |= 16384))), $h(t, e)) : pc(t);
  }
  function pc(e) {
    var t = e;
    do {
      if ((t.flags & 32768) !== 0) {
        $h(
          t,
          Al
        );
        return;
      }
      e = t.return;
      var n = y1(
        t.alternate,
        t,
        el
      );
      if (n !== null) {
        Oe = n;
        return;
      }
      if (t = t.sibling, t !== null) {
        Oe = t;
        return;
      }
      Oe = t = e;
    } while (t !== null);
    et === 0 && (et = 5);
  }
  function $h(e, t) {
    do {
      var n = b1(e.alternate, e);
      if (n !== null) {
        n.flags &= 32767, Oe = n;
        return;
      }
      if (n = e.return, n !== null && (n.flags |= 32768, n.subtreeFlags = 0, n.deletions = null), !t && (e = e.sibling, e !== null)) {
        Oe = e;
        return;
      }
      Oe = e = n;
    } while (e !== null);
    et = 6, Oe = null;
  }
  function Jh(e, t, n, l, r, u, p, S, O, k, V, Q) {
    e.cancelPendingCommit = null;
    do
      hc();
    while ($e !== 0);
    if ((He & 6) !== 0) throw Error(c(327));
    if (t !== null) {
      if (t === e.current) throw Error(c(177));
      e === Xe && (Oe = Xe = null, Ne = 0), xa = t, gn = e, Mn = n, gf = r, Gh = l, R1(
        e,
        t,
        n,
        p,
        S,
        O,
        Q
      );
    }
  }
  function R1(e, t, n, l, r, u, p) {
    var S = t.lanes | t.childLanes;
    if (hf = S, S |= Wu, eC(
      e,
      n,
      S,
      l,
      r,
      u
    ), mo = null, (n & 335544064) === n ? (vo = n1(e), l = 10262) : (vo = null, l = 10256), (t.subtreeFlags & l) !== 0 || (t.flags & l) !== 0 ? (e.callbackNode = null, e.callbackPriority = 0, U1(ai, function() {
      return xf(), null;
    })) : (e.callbackNode = null, e.callbackPriority = 0), tc = !1, l = (t.flags & 13878) !== 0, (t.subtreeFlags & 13878) !== 0 || l) {
      l = ie.T, ie.T = null, r = se.p, se.p = 2, u = He, He |= 4;
      try {
        S1(e, t, n);
      } finally {
        He = u, se.p = r, ie.T = l;
      }
    }
    $e = 1, tc ? fo = ex(
      p,
      e.containerInfo,
      vo,
      Sf,
      Ef,
      N1,
      Cf,
      xf,
      A1
    ) : (Sf(), Ef(), Cf());
  }
  function A1(e) {
    if ($e !== 0) {
      var t = gn.onRecoverableError;
      t(e, { componentStack: null });
    }
  }
  function N1() {
    $e === 3 && ($e = 0, Uh(xa, gn), $e = 4);
  }
  function Sf() {
    if ($e === 1) {
      $e = 0;
      var e = gn, t = xa, n = Mn, l = (t.flags & 13878) !== 0;
      if ((t.subtreeFlags & 13878) !== 0 || l) {
        l = ie.T, ie.T = null;
        var r = se.p;
        se.p = 2;
        var u = He;
        He |= 4;
        try {
          br = ac = !1, Dh(t, e, n), n = jf;
          var p = Av(e.containerInfo), S = n.focusedElem, O = n.selectionRange;
          if (p !== S && S && S.ownerDocument && Rv(
            S.ownerDocument.documentElement,
            S
          )) {
            if (O !== null && Qu(S)) {
              var k = O.start, V = O.end;
              if (V === void 0 && (V = k), "selectionStart" in S)
                S.selectionStart = k, S.selectionEnd = Math.min(
                  V,
                  S.value.length
                );
              else {
                var Q = S.ownerDocument || document, j = Q && Q.defaultView || window;
                if (j.getSelection) {
                  var I = j.getSelection(), ue = S.textContent.length, pe = Math.min(O.start, ue), xe = O.end === void 0 ? pe : Math.min(O.end, ue);
                  !I.extend && pe > xe && (p = xe, xe = pe, pe = p);
                  var H = Ov(
                    S,
                    pe
                  ), D = Ov(
                    S,
                    xe
                  );
                  if (H && D && (I.rangeCount !== 1 || I.anchorNode !== H.node || I.anchorOffset !== H.offset || I.focusNode !== D.node || I.focusOffset !== D.offset)) {
                    var G = Q.createRange();
                    G.setStart(H.node, H.offset), I.removeAllRanges(), pe > xe ? (I.addRange(G), I.extend(D.node, D.offset)) : (G.setEnd(D.node, D.offset), I.addRange(G));
                  }
                }
              }
            }
            for (Q = [], I = S; I = I.parentNode; )
              I.nodeType === 1 && Q.push({
                element: I,
                left: I.scrollLeft,
                top: I.scrollTop
              });
            for (typeof S.focus == "function" && S.focus(), S = 0; S < Q.length; S++) {
              var K = Q[S];
              K.element.scrollLeft = K.left, K.element.scrollTop = K.top;
            }
          }
          To = !!Uf, jf = Uf = null;
        } finally {
          He = u, se.p = r, ie.T = l;
        }
      }
      e.current = t, $e = 2;
    }
  }
  function Ef() {
    if ($e === 2) {
      $e = 0;
      var e = gn, t = xa, n = (t.flags & 8772) !== 0;
      if ((t.subtreeFlags & 8772) !== 0 || n) {
        n = ie.T, ie.T = null;
        var l = se.p;
        se.p = 2;
        var r = He;
        He |= 4;
        try {
          _h(e, t.alternate, t);
        } finally {
          He = r, se.p = l, ie.T = n;
        }
      }
      $e = 3;
    }
  }
  function Cf() {
    if ($e === 4 || $e === 3) {
      $e = 0;
      var e = fo;
      fo = null, qE();
      var t = gn, n = xa, l = Mn, r = Gh, u = (l & 335544064) === l ? 10262 : 10256;
      if ((n.subtreeFlags & u) !== 0 || (n.flags & u) !== 0 ? $e = 5 : ($e = 0, xa = gn = null, Wh(t, t.pendingLanes)), u = t.pendingLanes, u === 0 && (Ml = null), Nu(l), n = n.stateNode, Vt && typeof Vt.onCommitFiberRoot == "function")
        try {
          Vt.onCommitFiberRoot(
            Io,
            n,
            void 0,
            (n.current.flags & 128) === 128
          );
        } catch {
        }
      if (r !== null) {
        n = ie.T, u = se.p, se.p = 2, ie.T = null;
        try {
          for (var p = t.onRecoverableError, S = 0; S < r.length; S++) {
            var O = r[S];
            p(O.value, {
              componentStack: O.stack
            });
          }
        } finally {
          ie.T = n, se.p = u;
        }
      }
      if (r = mo, p = vo, vo = null, r !== null && (mo = null, p === null && (p = []), e !== null))
        for (O = 0; O < r.length; O++)
          n = (0, r[O])(
            p
          ), n !== void 0 && e.finished.finally(n);
      (Mn & 3) !== 0 && hc(), Dn(t), u = t.pendingLanes, (l & 261930) !== 0 && (u & 42) !== 0 ? t === dc ? xr++ : (xr = 0, dc = t) : (xr = 0, dc = null), wr(0);
    }
  }
  function Wh(e, t) {
    (e.pooledCacheLanes &= t) === 0 && (t = e.pooledCache, t != null && (e.pooledCache = null, ar(t)));
  }
  function hc() {
    return fo !== null && (fo.skipTransition(), fo = null), Sf(), Ef(), Cf(), xf();
  }
  function xf() {
    if ($e !== 5) return !1;
    var e = gn, t = hf;
    hf = 0;
    var n = Nu(Mn), l = ie.T, r = se.p;
    try {
      se.p = 32 > n ? 32 : n, ie.T = null, n = gf, gf = null;
      var u = gn, p = Mn;
      if ($e = 0, xa = gn = null, Mn = 0, (He & 6) !== 0) throw Error(c(331));
      var S = He;
      if (He |= 4, Bh(u.current), jh(
        u,
        u.current,
        p,
        n
      ), He = S, wr(0, !1), Vt && typeof Vt.onPostCommitFiberRoot == "function")
        try {
          Vt.onPostCommitFiberRoot(Io, u);
        } catch {
        }
      return !0;
    } finally {
      se.p = r, ie.T = l, Wh(e, t);
    }
  }
  function eg(e, t, n) {
    t = ln(n, t), t = ks(e.stateNode, t, 2), e = xl(e, t, 2), e !== null && (Yo(e, 2), Dn(e));
  }
  function Ie(e, t, n) {
    if (e.tag === 3)
      eg(e, e, n);
    else
      for (; t !== null; ) {
        if (t.tag === 3) {
          eg(
            t,
            e,
            n
          );
          break;
        } else if (t.tag === 1) {
          var l = t.stateNode;
          if (typeof t.type.getDerivedStateFromError == "function" || typeof l.componentDidCatch == "function" && (Ml === null || !Ml.has(l))) {
            e = ln(n, e), n = Fp(2), l = xl(t, n, 2), l !== null && ($p(
              n,
              l,
              t,
              e
            ), Yo(l, 2), Dn(l));
            break;
          }
        }
        t = t.return;
      }
  }
  function wf(e, t, n) {
    var l = e.pingCache;
    if (l === null) {
      l = e.pingCache = new x1();
      var r = /* @__PURE__ */ new Set();
      l.set(t, r);
    } else
      r = l.get(t), r === void 0 && (r = /* @__PURE__ */ new Set(), l.set(t, r));
    r.has(n) || (vf = !0, r.add(n), e = M1.bind(null, e, t, n), t.then(e, e));
  }
  function M1(e, t, n) {
    var l = e.pingCache;
    l !== null && l.delete(t), e.pingedLanes |= e.suspendedLanes & n, e.warmLanes &= ~n, Xe === e && (Ne & n) === n && ((et === 4 || et === 3 && (Ne & 62914560) === Ne && 300 > It() - uc) && (He & 2) === 0 ? ho(e, 0) : cc |= n, so === Ne && (so = 0)), Dn(e);
  }
  function tg(e, t) {
    t === 0 && (t = Pm()), e = ia(e, t), e !== null && (Yo(e, t), Dn(e));
  }
  function D1(e) {
    var t = e.memoizedState, n = 0;
    t !== null && (n = t.retryLane), tg(e, n);
  }
  function z1(e, t) {
    var n = 0;
    switch (e.tag) {
      case 31:
      case 13:
        var l = e.stateNode, r = e.memoizedState;
        r !== null && (n = r.retryLane);
        break;
      case 19:
        l = e.stateNode;
        break;
      case 22:
        l = e.stateNode._retryCache;
        break;
      default:
        throw Error(c(314));
    }
    l !== null && l.delete(t), tg(e, n);
  }
  function U1(e, t) {
    return _u(e, t);
  }
  var yo = null, bo = null, Tf = !1, gc = !1, _f = !1, zl = 0;
  function Dn(e) {
    e !== bo && e.next === null && (bo === null ? yo = bo = e : bo = bo.next = e), gc = !0, Tf || (Tf = !0, L1());
  }
  function wr(e, t) {
    if (!_f && gc) {
      _f = !0;
      do
        for (var n = !1, l = yo; l !== null; ) {
          if (e !== 0) {
            var r = l.pendingLanes;
            if (r === 0) var u = 0;
            else {
              var p = l.suspendedLanes, S = l.pingedLanes;
              u = (1 << 31 - Yt(42 | e) + 1) - 1, u &= r & ~(p & ~S), u = u & 201326741 ? u & 201326741 | 1 : u ? u | 2 : 0;
            }
            u !== 0 && (n = !0, og(l, u));
          } else
            u = Ne, u = ci(
              l,
              l === Xe ? u : 0,
              l.cancelPendingCommit !== null || l.timeoutHandle !== -1
            ), (u & 3) === 0 || Vo(l, u) || (n = !0, og(l, u));
          l = l.next;
        }
      while (n);
      _f = !1;
    }
  }
  function j1() {
    ng();
  }
  function ng() {
    gc = Tf = !1;
    var e = 0;
    zl !== 0 && K1() && (e = zl);
    for (var t = It(), n = null, l = yo; l !== null; ) {
      var r = l.next, u = lg(l, t);
      u === 0 ? (l.next = null, n === null ? yo = r : n.next = r, r === null && (bo = n)) : (n = l, (e !== 0 || (u & 3) !== 0) && (gc = !0)), l = r;
    }
    $e !== 0 && $e !== 5 || wr(e), zl !== 0 && (zl = 0);
  }
  function lg(e, t) {
    for (var n = e.suspendedLanes, l = e.pingedLanes, r = e.expirationTimes, u = e.pendingLanes & -62914561; 0 < u; ) {
      var p = 31 - Yt(u), S = 1 << p, O = r[p];
      O === -1 ? ((S & n) === 0 || (S & l) !== 0) && (r[p] = WE(S, t)) : O <= t && (e.expiredLanes |= S), u &= ~S;
    }
    if (t = Xe, n = Ne, n = ci(
      e,
      e === t ? n : 0,
      e.cancelPendingCommit !== null || e.timeoutHandle !== -1
    ), l = e.callbackNode, n === 0 || e === t && (Ge === 2 || Ge === 9) || e.cancelPendingCommit !== null)
      return l !== null && l !== null && Ou(l), e.callbackNode = null, e.callbackPriority = 0;
    if ((n & 3) === 0 || Vo(e, n)) {
      if (t = n & -n, t === e.callbackPriority) return t;
      switch (l !== null && Ou(l), Nu(n)) {
        case 2:
        case 8:
          n = Hm;
          break;
        case 32:
          n = ai;
          break;
        case 268435456:
          n = Bm;
          break;
        default:
          n = ai;
      }
      return l = ag.bind(null, e), n = _u(n, l), e.callbackPriority = t, e.callbackNode = n, t;
    }
    return l !== null && l !== null && Ou(l), e.callbackPriority = 2, e.callbackNode = null, 2;
  }
  function ag(e, t) {
    if ($e !== 0 && $e !== 5)
      return e.callbackNode = null, e.callbackPriority = 0, null;
    var n = e.callbackNode;
    if (hc() && e.callbackNode !== n)
      return null;
    var l = Ne;
    return l = ci(
      e,
      e === Xe ? l : 0,
      e.cancelPendingCommit !== null || e.timeoutHandle !== -1
    ), l === 0 ? null : (Vh(e, l, t), lg(e, It()), e.callbackNode != null && e.callbackNode === n ? ag.bind(null, e) : null);
  }
  function og(e, t) {
    if (hc()) return null;
    Vh(e, t, !0);
  }
  function L1() {
    Z1(function() {
      (He & 6) !== 0 ? _u(
        Lm,
        j1
      ) : ng();
    });
  }
  function Of() {
    if (zl === 0) {
      var e = ma;
      e === 0 && (e = oi, oi <<= 1, (oi & 261888) === 0 && (oi = 256)), zl = e;
    }
    return zl;
  }
  function rg(e) {
    return e == null || typeof e == "symbol" || typeof e == "boolean" ? null : typeof e == "function" ? e : mi(e);
  }
  function H1(e, t, n, l, r) {
    if (t === "submit" && n && n.stateNode === r) {
      var u = rg(
        (r[Ut] || null).action
      ), p = l.submitter;
      p && (t = (t = p[Ut] || null) ? rg(t.formAction) : p.getAttribute("formAction"), t !== null && (u = t, p = null));
      var S = new gi(
        "action",
        "action",
        null,
        l,
        r
      );
      e.push({
        event: S,
        listeners: [
          {
            instance: null,
            listener: function() {
              if (l.defaultPrevented) {
                if (zl !== 0) {
                  var O = new FormData(r, p);
                  Us(
                    n,
                    {
                      pending: !0,
                      data: O,
                      method: r.method,
                      action: u
                    },
                    null,
                    O
                  );
                }
              } else
                typeof u == "function" && (S.preventDefault(), O = new FormData(r, p), Us(
                  n,
                  {
                    pending: !0,
                    data: O,
                    method: r.method,
                    action: u
                  },
                  u,
                  O
                ));
            },
            currentTarget: r
          }
        ]
      });
    }
  }
  for (var Rf = 0; Rf < Ju.length; Rf++) {
    var Af = Ju[Rf], B1 = Af.toLowerCase(), k1 = Af[0].toUpperCase() + Af.slice(1);
    mn(
      B1,
      "on" + k1
    );
  }
  mn(Dv, "onAnimationEnd"), mn(zv, "onAnimationIteration"), mn(Uv, "onAnimationStart"), mn("dblclick", "onDoubleClick"), mn("focusin", "onFocus"), mn("focusout", "onBlur"), mn(QC, "onTransitionRun"), mn(ZC, "onTransitionStart"), mn(FC, "onTransitionCancel"), mn(jv, "onTransitionEnd"), Pa("onMouseEnter", ["mouseout", "mouseover"]), Pa("onMouseLeave", ["mouseout", "mouseover"]), Pa("onPointerEnter", ["pointerout", "pointerover"]), Pa("onPointerLeave", ["pointerout", "pointerover"]), aa(
    "onChange",
    "change click focusin focusout input keydown keyup selectionchange".split(" ")
  ), aa(
    "onSelect",
    "focusout contextmenu dragend focusin keydown keyup mousedown mouseup selectionchange".split(
      " "
    )
  ), aa("onBeforeInput", [
    "compositionend",
    "keypress",
    "textInput",
    "paste"
  ]), aa(
    "onCompositionEnd",
    "compositionend focusout keydown keypress keyup mousedown".split(" ")
  ), aa(
    "onCompositionStart",
    "compositionstart focusout keydown keypress keyup mousedown".split(" ")
  ), aa(
    "onCompositionUpdate",
    "compositionupdate focusout keydown keypress keyup mousedown".split(" ")
  );
  var Tr = "abort canplay canplaythrough durationchange emptied encrypted ended error loadeddata loadedmetadata loadstart pause play playing progress ratechange resize seeked seeking stalled suspend timeupdate volumechange waiting".split(
    " "
  ), P1 = new Set(
    "beforetoggle cancel close invalid load scroll scrollend toggle".split(" ").concat(Tr)
  );
  function ig(e, t) {
    t = (t & 4) !== 0;
    for (var n = 0; n < e.length; n++) {
      var l = e[n], r = l.event;
      l = l.listeners;
      e: {
        var u = void 0;
        if (t)
          for (var p = l.length - 1; 0 <= p; p--) {
            var S = l[p], O = S.instance, k = S.currentTarget;
            if (S = S.listener, O !== u && r.isPropagationStopped())
              break e;
            u = S, r.currentTarget = k;
            try {
              u(r);
            } catch (V) {
              Si(V);
            }
            r.currentTarget = null, u = O;
          }
        else
          for (p = 0; p < l.length; p++) {
            if (S = l[p], O = S.instance, k = S.currentTarget, S = S.listener, O !== u && r.isPropagationStopped())
              break e;
            u = S, r.currentTarget = k;
            try {
              u(r);
            } catch (V) {
              Si(V);
            }
            r.currentTarget = null, u = O;
          }
      }
    }
  }
  function Re(e, t) {
    var n = t[Xm];
    n === void 0 && (n = t[Xm] = /* @__PURE__ */ new Set());
    var l = e + "__bubble";
    n.has(l) || (cg(t, e, 2, !1), n.add(l));
  }
  function Nf(e, t, n) {
    var l = 0;
    t && (l |= 4), cg(
      n,
      e,
      l,
      t
    );
  }
  var yc = "_reactListening" + Math.random().toString(36).slice(2);
  function Mf(e) {
    if (!e[yc]) {
      e[yc] = !0, Zm.forEach(function(n) {
        n !== "selectionchange" && (P1.has(n) || Nf(n, !1, e), Nf(n, !0, e));
      });
      var t = e.nodeType === 9 ? e : e.ownerDocument;
      t === null || t[yc] || (t[yc] = !0, Nf("selectionchange", !1, t));
    }
  }
  function cg(e, t, n, l) {
    switch ($g(t)) {
      case 2:
        var r = Dx;
        break;
      case 8:
        r = zx;
        break;
      default:
        r = $f;
    }
    n = r.bind(
      null,
      t,
      n,
      e
    ), r = void 0, !Bu || t !== "touchstart" && t !== "touchmove" && t !== "wheel" || (r = !0), l ? r !== void 0 ? e.addEventListener(t, n, {
      capture: !0,
      passive: r
    }) : e.addEventListener(t, n, !0) : r !== void 0 ? e.addEventListener(t, n, {
      passive: r
    }) : e.addEventListener(t, n, !1);
  }
  function Df(e, t, n, l, r) {
    var u = l;
    if ((t & 1) === 0 && (t & 2) === 0 && l !== null)
      e: for (; ; ) {
        if (l === null) return;
        var p = l.tag;
        if (p === 3 || p === 4) {
          var S = l.stateNode.containerInfo;
          if (S === r) break;
          if (p === 4)
            for (p = l.return; p !== null; ) {
              var O = p.tag;
              if ((O === 3 || O === 4) && p.stateNode.containerInfo === r)
                return;
              p = p.return;
            }
          for (; S !== null; ) {
            if (p = la(S), p === null) return;
            if (O = p.tag, O === 5 || O === 6 || O === 26 || O === 27) {
              l = u = p;
              continue e;
            }
            S = S.parentNode;
          }
        }
        l = l.return;
      }
    cv(function() {
      var k = u, V = Lu(n), Q = [];
      e: {
        var j = Lv.get(e);
        if (j !== void 0) {
          var I = gi, ue = e;
          switch (e) {
            case "keypress":
              if (pi(n) === 0) break e;
            case "keydown":
            case "keyup":
              I = wC;
              break;
            case "focusin":
              ue = "focus", I = Iu;
              break;
            case "focusout":
              ue = "blur", I = Iu;
              break;
            case "beforeblur":
            case "afterblur":
              I = Iu;
              break;
            case "click":
              if (n.button === 2) break e;
            case "auxclick":
            case "dblclick":
            case "mousedown":
            case "mousemove":
            case "mouseup":
            case "mouseout":
            case "mouseover":
            case "contextmenu":
              I = fv;
              break;
            case "drag":
            case "dragend":
            case "dragenter":
            case "dragexit":
            case "dragleave":
            case "dragover":
            case "dragstart":
            case "drop":
              I = dC;
              break;
            case "touchcancel":
            case "touchend":
            case "touchmove":
            case "touchstart":
              I = AC;
              break;
            case Dv:
            case zv:
            case Uv:
              I = pC;
              break;
            case jv:
              I = MC;
              break;
            case "scroll":
            case "scrollend":
              I = sC;
              break;
            case "wheel":
              I = zC;
              break;
            case "copy":
            case "cut":
            case "paste":
              I = gC;
              break;
            case "gotpointercapture":
            case "lostpointercapture":
            case "pointercancel":
            case "pointerdown":
            case "pointermove":
            case "pointerout":
            case "pointerover":
            case "pointerup":
              I = mv;
              break;
            case "submit":
              I = OC;
              break;
            case "toggle":
            case "beforetoggle":
              I = jC;
          }
          var pe = (t & 4) !== 0, xe = !pe && (e === "scroll" || e === "scrollend"), H = pe ? j !== null ? j + "Capture" : null : j;
          pe = [];
          for (var D = k, G; D !== null; ) {
            var K = D;
            if (G = K.stateNode, K = K.tag, K !== 5 && K !== 26 && K !== 27 || G === null || H === null || (K = Ko(D, H), K != null && pe.push(
              _r(D, K, G)
            )), xe) break;
            D = D.return;
          }
          0 < pe.length && (j = new I(
            j,
            ue,
            null,
            n,
            V
          ), Q.push({ event: j, listeners: pe }));
        }
      }
      if ((t & 7) === 0) {
        e: {
          if (I = e === "mouseover" || e === "pointerover", j = e === "mouseout" || e === "pointerout", I && n !== ju && (ue = n.relatedTarget || n.fromElement) && (la(ue) || ue[Ha]))
            break e;
          (j || I) && (ue = V.window === V ? V : (I = V.ownerDocument) ? I.defaultView || I.parentWindow : window, j ? (I = n.relatedTarget || n.toElement, j = k, I = I ? la(I) : null, I !== null && (xe = d(I), pe = I.tag, I !== xe || pe !== 5 && pe !== 27 && pe !== 6) && (I = null)) : (j = null, I = k), j !== I && (pe = fv, K = "onMouseLeave", H = "onMouseEnter", D = "mouse", (e === "pointerout" || e === "pointerover") && (pe = mv, K = "onPointerLeave", H = "onPointerEnter", D = "pointer"), xe = j == null ? ue : Xo(j), G = I == null ? ue : Xo(I), ue = new pe(
            K,
            D + "leave",
            j,
            n,
            V
          ), ue.target = xe, ue.relatedTarget = G, K = null, la(V) === k && (pe = new pe(
            H,
            D + "enter",
            I,
            n,
            V
          ), pe.target = G, pe.relatedTarget = xe, K = pe), xe = K, pe = j && I ? P(
            j,
            I,
            G1
          ) : null, j !== null && ug(
            Q,
            ue,
            j,
            pe,
            !1
          ), I !== null && xe !== null && ug(
            Q,
            xe,
            I,
            pe,
            !0
          )));
        }
        e: {
          if (j = k ? Xo(k) : window, I = j.nodeName && j.nodeName.toLowerCase(), I === "select" || I === "input" && j.type === "file")
            var fe = Ev;
          else if (bv(j))
            if (Cv)
              fe = qC;
            else {
              fe = VC;
              var Me = IC;
            }
          else
            I = j.nodeName, !I || I.toLowerCase() !== "input" || j.type !== "checkbox" && j.type !== "radio" ? k && Uu(k.elementType) && (fe = Ev) : fe = YC;
          if (fe && (fe = fe(e, k))) {
            Sv(
              Q,
              fe,
              n,
              V
            );
            break e;
          }
          Me && Me(e, j, k);
        }
        switch (Me = k ? Xo(k) : window, e) {
          case "focusin":
            (bv(Me) || Me.contentEditable === "true") && (Xa = Me, Zu = k, tr = null);
            break;
          case "focusout":
            tr = Zu = Xa = null;
            break;
          case "mousedown":
            Fu = !0;
            break;
          case "contextmenu":
          case "mouseup":
          case "dragend":
            Fu = !1, Nv(Q, n, V);
            break;
          case "selectionchange":
            if (KC) break;
          case "keydown":
          case "keyup":
            Nv(Q, n, V);
        }
        var he;
        if (Yu)
          e: {
            switch (e) {
              case "compositionstart":
                var Se = "onCompositionStart";
                break e;
              case "compositionend":
                Se = "onCompositionEnd";
                break e;
              case "compositionupdate":
                Se = "onCompositionUpdate";
                break e;
            }
            Se = void 0;
          }
        else
          qa ? gv(e, n) && (Se = "onCompositionEnd") : e === "keydown" && n.keyCode === 229 && (Se = "onCompositionStart");
        Se && (vv && n.locale !== "ko" && (qa || Se !== "onCompositionStart" ? Se === "onCompositionEnd" && qa && (he = uv()) : (vl = V, ku = "value" in vl ? vl.value : vl.textContent, qa = !0)), Me = bc(k, Se), 0 < Me.length && (Se = new dv(
          Se,
          e,
          null,
          n,
          V
        ), Q.push({ event: Se, listeners: Me }), he ? Se.data = he : (he = yv(n), he !== null && (Se.data = he)))), (he = HC ? BC(e, n) : kC(e, n)) && (Se = bc(k, "onBeforeInput"), 0 < Se.length && (Me = new dv(
          "onBeforeInput",
          "beforeinput",
          null,
          n,
          V
        ), Q.push({
          event: Me,
          listeners: Se
        }), Me.data = he)), H1(
          Q,
          e,
          k,
          n,
          V
        );
      }
      ig(Q, t);
    });
  }
  function _r(e, t, n) {
    return {
      instance: e,
      listener: t,
      currentTarget: n
    };
  }
  function bc(e, t) {
    for (var n = t + "Capture", l = []; e !== null; ) {
      var r = e, u = r.stateNode;
      if (r = r.tag, r !== 5 && r !== 26 && r !== 27 || u === null || (r = Ko(e, n), r != null && l.unshift(
        _r(e, r, u)
      ), r = Ko(e, t), r != null && l.push(
        _r(e, r, u)
      )), e.tag === 3) return l;
      e = e.return;
    }
    return [];
  }
  function G1(e) {
    if (e === null) return null;
    do
      e = e.return;
    while (e && e.tag !== 5 && e.tag !== 27);
    return e || null;
  }
  function ug(e, t, n, l, r) {
    for (var u = t._reactName, p = []; n !== null && n !== l; ) {
      var S = n, O = S.alternate, k = S.stateNode;
      if (S = S.tag, O !== null && O === l) break;
      S !== 5 && S !== 26 && S !== 27 || k === null || (O = k, r ? (k = Ko(n, u), k != null && p.unshift(
        _r(n, k, O)
      )) : r || (k = Ko(n, u), k != null && p.push(
        _r(n, k, O)
      ))), n = n.return;
    }
    p.length !== 0 && e.push({ event: t, listeners: p });
  }
  var I1 = /\r\n?/g, V1 = /\u0000|\uFFFD/g;
  function sg(e) {
    return (typeof e == "string" ? e : "" + e).replace(I1, `
`).replace(V1, "");
  }
  function fg(e, t) {
    return t = sg(t), sg(e) === t;
  }
  function Ve(e, t, n, l, r, u) {
    switch (n) {
      case "children":
        if (typeof l == "string")
          t === "body" || t === "textarea" && l === "" || Ia(e, l);
        else if (typeof l == "number" || typeof l == "bigint")
          t !== "body" && Ia(e, "" + l);
        else return;
        break;
      case "className":
        di(e, "class", l);
        break;
      case "tabIndex":
        di(e, "tabindex", l);
        break;
      case "dir":
      case "role":
      case "viewBox":
      case "width":
      case "height":
        di(e, n, l);
        break;
      case "style":
        rv(e, l, u);
        return;
      case "data":
        if (t !== "object") {
          di(e, "data", l);
          break;
        }
      case "src":
      case "href":
        if (l === "" && (t !== "a" || n !== "href")) {
          e.removeAttribute(n);
          break;
        }
        if (l == null || typeof l == "function" || typeof l == "symbol" || typeof l == "boolean") {
          e.removeAttribute(n);
          break;
        }
        l = mi(l), e.setAttribute(n, l);
        break;
      case "action":
      case "formAction":
        if (typeof l == "function") {
          e.setAttribute(
            n,
            "javascript:throw new Error('A React form was unexpectedly submitted. If you called form.submit() manually, consider using form.requestSubmit() instead. If you\\'re trying to use event.stopPropagation() in a submit event handler, consider also calling event.preventDefault().')"
          );
          break;
        } else
          typeof u == "function" && (n === "formAction" ? (t !== "input" && Ve(e, t, "name", r.name, r, null), Ve(
            e,
            t,
            "formEncType",
            r.formEncType,
            r,
            null
          ), Ve(
            e,
            t,
            "formMethod",
            r.formMethod,
            r,
            null
          ), Ve(
            e,
            t,
            "formTarget",
            r.formTarget,
            r,
            null
          )) : (Ve(e, t, "encType", r.encType, r, null), Ve(e, t, "method", r.method, r, null), Ve(e, t, "target", r.target, r, null)));
        if (l == null || typeof l == "symbol" || typeof l == "boolean") {
          e.removeAttribute(n);
          break;
        }
        l = mi(l), e.setAttribute(n, l);
        break;
      case "onClick":
        l != null && (e.onclick = Cn);
        return;
      case "onScroll":
        l != null && Re("scroll", e);
        return;
      case "onScrollEnd":
        l != null && Re("scrollend", e);
        return;
      case "dangerouslySetInnerHTML":
        if (l != null) {
          if (typeof l != "object" || !("__html" in l))
            throw Error(c(61));
          if (n = l.__html, n != null) {
            if (r.children != null) throw Error(c(60));
            u?.__html !== n && (e.innerHTML = n);
          }
        }
        break;
      case "multiple":
        e.multiple = l && typeof l != "function" && typeof l != "symbol";
        break;
      case "muted":
        e.muted = l && typeof l != "function" && typeof l != "symbol";
        break;
      case "suppressContentEditableWarning":
      case "suppressHydrationWarning":
      case "defaultValue":
      case "defaultChecked":
      case "innerHTML":
      case "ref":
        break;
      case "autoFocus":
        break;
      case "xlinkHref":
        if (l == null || typeof l == "function" || typeof l == "boolean" || typeof l == "symbol") {
          e.removeAttribute("xlink:href");
          break;
        }
        n = mi(l), e.setAttributeNS(
          "http://www.w3.org/1999/xlink",
          "xlink:href",
          n
        );
        break;
      case "contentEditable":
      case "spellCheck":
      case "draggable":
      case "value":
      case "autoReverse":
      case "externalResourcesRequired":
      case "focusable":
      case "preserveAlpha":
        l != null && typeof l != "function" && typeof l != "symbol" ? e.setAttribute(n, l) : e.removeAttribute(n);
        break;
      case "inert":
      case "allowFullScreen":
      case "async":
      case "autoPlay":
      case "controls":
      case "credentialless":
      case "default":
      case "defer":
      case "disabled":
      case "disablePictureInPicture":
      case "disableRemotePlayback":
      case "formNoValidate":
      case "hidden":
      case "loop":
      case "noModule":
      case "noValidate":
      case "open":
      case "playsInline":
      case "readOnly":
      case "required":
      case "reversed":
      case "scoped":
      case "seamless":
      case "itemScope":
        l && typeof l != "function" && typeof l != "symbol" ? e.setAttribute(n, "") : e.removeAttribute(n);
        break;
      case "capture":
      case "download":
        l === !0 ? e.setAttribute(n, "") : l !== !1 && l != null && typeof l != "function" && typeof l != "symbol" ? e.setAttribute(n, l) : e.removeAttribute(n);
        break;
      case "cols":
      case "rows":
      case "size":
      case "span":
        l != null && typeof l != "function" && typeof l != "symbol" && !isNaN(l) && 1 <= l ? e.setAttribute(n, l) : e.removeAttribute(n);
        break;
      case "rowSpan":
      case "start":
        l == null || typeof l == "function" || typeof l == "symbol" || isNaN(l) ? e.removeAttribute(n) : e.setAttribute(n, l);
        break;
      case "popover":
        Re("beforetoggle", e), Re("toggle", e), fi(e, "popover", l);
        break;
      case "xlinkActuate":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:actuate",
          l
        );
        break;
      case "xlinkArcrole":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:arcrole",
          l
        );
        break;
      case "xlinkRole":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:role",
          l
        );
        break;
      case "xlinkShow":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:show",
          l
        );
        break;
      case "xlinkTitle":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:title",
          l
        );
        break;
      case "xlinkType":
        In(
          e,
          "http://www.w3.org/1999/xlink",
          "xlink:type",
          l
        );
        break;
      case "xmlBase":
        In(
          e,
          "http://www.w3.org/XML/1998/namespace",
          "xml:base",
          l
        );
        break;
      case "xmlLang":
        In(
          e,
          "http://www.w3.org/XML/1998/namespace",
          "xml:lang",
          l
        );
        break;
      case "xmlSpace":
        In(
          e,
          "http://www.w3.org/XML/1998/namespace",
          "xml:space",
          l
        );
        break;
      case "is":
        fi(e, "is", l);
        break;
      case "innerText":
      case "textContent":
        return;
      default:
        if (!(2 < n.length) || n[0] !== "o" && n[0] !== "O" || n[1] !== "n" && n[1] !== "N")
          n = cC.get(n) || n, fi(e, n, l);
        else return;
    }
    Ue = !0;
  }
  function zf(e, t, n, l, r, u) {
    switch (n) {
      case "style":
        rv(e, l, u);
        return;
      case "dangerouslySetInnerHTML":
        if (l != null) {
          if (typeof l != "object" || !("__html" in l))
            throw Error(c(61));
          if (n = l.__html, n != null) {
            if (r.children != null) throw Error(c(60));
            u?.__html !== n && (e.innerHTML = n);
          }
        }
        break;
      case "children":
        if (typeof l == "string") Ia(e, l);
        else if (typeof l == "number" || typeof l == "bigint")
          Ia(e, "" + l);
        else return;
        break;
      case "onScroll":
        l != null && Re("scroll", e);
        return;
      case "onScrollEnd":
        l != null && Re("scrollend", e);
        return;
      case "onClick":
        l != null && (e.onclick = Cn);
        return;
      case "suppressContentEditableWarning":
      case "suppressHydrationWarning":
      case "innerHTML":
      case "ref":
        return;
      case "innerText":
      case "textContent":
        return;
      default:
        if (!Fm.hasOwnProperty(n))
          e: {
            if (n[0] === "o" && n[1] === "n" && (r = n.endsWith("Capture"), u = n.slice(2, r ? n.length - 7 : void 0), t = e[Ut] || null, t = t != null ? t[n] : null, typeof t == "function" && e.removeEventListener(u, t, r), typeof l == "function")) {
              typeof t != "function" && t !== null && (n in e ? e[n] = null : e.hasAttribute(n) && e.removeAttribute(n)), e.addEventListener(u, l, r);
              break e;
            }
            Ue = !0, n in e ? e[n] = l : l === !0 ? e.setAttribute(n, "") : fi(e, n, l);
          }
        return;
    }
    Ue = !0;
  }
  function xt(e, t, n) {
    switch (t) {
      case "div":
      case "span":
      case "svg":
      case "path":
      case "a":
      case "g":
      case "p":
      case "li":
        break;
      case "img":
        Re("error", e), Re("load", e);
        var l = !1, r = !1, u;
        for (u in n)
          if (n.hasOwnProperty(u)) {
            var p = n[u];
            if (p != null)
              switch (u) {
                case "src":
                  l = !0;
                  break;
                case "srcSet":
                  r = !0;
                  break;
                case "children":
                case "dangerouslySetInnerHTML":
                  throw Error(c(137, t));
                default:
                  Ve(e, t, u, p, n, null);
              }
          }
        r && Ve(e, t, "srcSet", n.srcSet, n, null), l && Ve(e, t, "src", n.src, n, null);
        return;
      case "input":
        Re("invalid", e);
        var S = u = p = r = null, O = null, k = null;
        for (l in n)
          if (n.hasOwnProperty(l)) {
            var V = n[l];
            if (V != null)
              switch (l) {
                case "name":
                  r = V;
                  break;
                case "type":
                  p = V;
                  break;
                case "checked":
                  O = V;
                  break;
                case "defaultChecked":
                  k = V;
                  break;
                case "value":
                  u = V;
                  break;
                case "defaultValue":
                  S = V;
                  break;
                case "children":
                case "dangerouslySetInnerHTML":
                  if (V != null)
                    throw Error(c(137, t));
                  break;
                default:
                  Ve(e, t, l, V, n, null);
              }
          }
        nv(
          e,
          u,
          S,
          O,
          k,
          p,
          r,
          !1
        );
        return;
      case "select":
        Re("invalid", e), l = p = u = null;
        for (r in n)
          if (n.hasOwnProperty(r) && (S = n[r], S != null))
            switch (r) {
              case "value":
                u = S;
                break;
              case "defaultValue":
                p = S;
                break;
              case "multiple":
                l = S;
              default:
                Ve(e, t, r, S, n, null);
            }
        t = u, n = p, e.multiple = !!l, t != null ? Ga(e, !!l, t, !1) : n != null && Ga(e, !!l, n, !0);
        return;
      case "textarea":
        Re("invalid", e), u = r = l = null;
        for (p in n)
          if (n.hasOwnProperty(p) && (S = n[p], S != null))
            switch (p) {
              case "value":
                l = S;
                break;
              case "defaultValue":
                r = S;
                break;
              case "children":
                u = S;
                break;
              case "dangerouslySetInnerHTML":
                if (S != null) throw Error(c(91));
                break;
              default:
                Ve(e, t, p, S, n, null);
            }
        av(e, l, r, u);
        return;
      case "option":
        for (O in n)
          n.hasOwnProperty(O) && (l = n[O], l != null) && (O === "selected" ? e.selected = l && typeof l != "function" && typeof l != "symbol" : Ve(e, t, O, l, n, null));
        return;
      case "dialog":
        Re("beforetoggle", e), Re("toggle", e), Re("cancel", e), Re("close", e);
        break;
      case "iframe":
      case "object":
        Re("load", e);
        break;
      case "video":
      case "audio":
        for (l = 0; l < Tr.length; l++)
          Re(Tr[l], e);
        break;
      case "image":
        Re("error", e), Re("load", e);
        break;
      case "details":
        Re("toggle", e);
        break;
      case "embed":
      case "source":
      case "link":
        Re("error", e), Re("load", e);
      case "area":
      case "base":
      case "br":
      case "col":
      case "hr":
      case "keygen":
      case "meta":
      case "param":
      case "track":
      case "wbr":
      case "menuitem":
        for (k in n)
          if (n.hasOwnProperty(k) && (l = n[k], l != null))
            switch (k) {
              case "children":
              case "dangerouslySetInnerHTML":
                throw Error(c(137, t));
              default:
                Ve(e, t, k, l, n, null);
            }
        return;
      default:
        if (Uu(t)) {
          for (V in n)
            n.hasOwnProperty(V) && (l = n[V], l !== void 0 && zf(
              e,
              t,
              V,
              l,
              n,
              void 0
            ));
          return;
        }
    }
    for (S in n)
      n.hasOwnProperty(S) && (l = n[S], l != null && Ve(e, t, S, l, n, null));
  }
  var Y1 = {};
  function q1(e, t, n, l) {
    switch (t) {
      case "div":
      case "span":
      case "svg":
      case "path":
      case "a":
      case "g":
      case "p":
      case "li":
        break;
      case "input":
        var r = null, u = null, p = null, S = null, O = null, k = null, V = null;
        for (I in n) {
          var Q = n[I];
          if (n.hasOwnProperty(I) && Q != null)
            switch (I) {
              case "checked":
                break;
              case "value":
                break;
              case "defaultValue":
                O = Q;
              default:
                l.hasOwnProperty(I) || Ve(e, t, I, null, l, Q);
            }
        }
        for (var j in l) {
          var I = l[j];
          if (Q = n[j], l.hasOwnProperty(j) && (I != null || Q != null))
            switch (j) {
              case "type":
                I !== Q && (Ue = !0), u = I;
                break;
              case "name":
                I !== Q && (Ue = !0), r = I;
                break;
              case "checked":
                I !== Q && (Ue = !0), k = I;
                break;
              case "defaultChecked":
                I !== Q && (Ue = !0), V = I;
                break;
              case "value":
                I !== Q && (Ue = !0), p = I;
                break;
              case "defaultValue":
                I !== Q && (Ue = !0), S = I;
                break;
              case "children":
              case "dangerouslySetInnerHTML":
                if (I != null)
                  throw Error(c(137, t));
                break;
              default:
                I !== Q && Ve(
                  e,
                  t,
                  j,
                  I,
                  l,
                  Q
                );
            }
        }
        Du(
          e,
          p,
          S,
          O,
          k,
          V,
          u,
          r
        );
        return;
      case "select":
        I = p = S = j = null;
        for (u in n)
          if (O = n[u], n.hasOwnProperty(u) && O != null)
            switch (u) {
              case "value":
                break;
              case "multiple":
                I = O;
              default:
                l.hasOwnProperty(u) || Ve(
                  e,
                  t,
                  u,
                  null,
                  l,
                  O
                );
            }
        for (r in l)
          if (u = l[r], O = n[r], l.hasOwnProperty(r) && (u != null || O != null))
            switch (r) {
              case "value":
                u !== O && (Ue = !0), j = u;
                break;
              case "defaultValue":
                u !== O && (Ue = !0), S = u;
                break;
              case "multiple":
                u !== O && (Ue = !0), p = u;
              default:
                u !== O && Ve(
                  e,
                  t,
                  r,
                  u,
                  l,
                  O
                );
            }
        t = S, n = p, l = I, j != null ? Ga(e, !!n, j, !1) : !!l != !!n && (t != null ? Ga(e, !!n, t, !0) : Ga(e, !!n, n ? [] : "", !1));
        return;
      case "textarea":
        I = j = null;
        for (S in n)
          if (r = n[S], n.hasOwnProperty(S) && r != null && !l.hasOwnProperty(S))
            switch (S) {
              case "value":
                break;
              case "children":
                break;
              default:
                Ve(e, t, S, null, l, r);
            }
        for (p in l)
          if (r = l[p], u = n[p], l.hasOwnProperty(p) && (r != null || u != null))
            switch (p) {
              case "value":
                r !== u && (Ue = !0), j = r;
                break;
              case "defaultValue":
                r !== u && (Ue = !0), I = r;
                break;
              case "children":
                break;
              case "dangerouslySetInnerHTML":
                if (r != null) throw Error(c(91));
                break;
              default:
                r !== u && Ve(e, t, p, r, l, u);
            }
        lv(e, j, I);
        return;
      case "option":
        for (var ue in n)
          j = n[ue], n.hasOwnProperty(ue) && j != null && !l.hasOwnProperty(ue) && (ue === "selected" ? e.selected = !1 : Ve(
            e,
            t,
            ue,
            null,
            l,
            j
          ));
        for (O in l)
          j = l[O], I = n[O], l.hasOwnProperty(O) && j !== I && (j != null || I != null) && (O === "selected" ? (j !== I && (Ue = !0), e.selected = j && typeof j != "function" && typeof j != "symbol") : Ve(
            e,
            t,
            O,
            j,
            l,
            I
          ));
        return;
      case "img":
      case "link":
      case "area":
      case "base":
      case "br":
      case "col":
      case "embed":
      case "hr":
      case "keygen":
      case "meta":
      case "param":
      case "source":
      case "track":
      case "wbr":
      case "menuitem":
        for (var pe in n)
          j = n[pe], n.hasOwnProperty(pe) && j != null && !l.hasOwnProperty(pe) && Ve(e, t, pe, null, l, j);
        for (k in l)
          if (j = l[k], I = n[k], l.hasOwnProperty(k) && j !== I && (j != null || I != null))
            switch (k) {
              case "children":
              case "dangerouslySetInnerHTML":
                if (j != null)
                  throw Error(c(137, t));
                break;
              default:
                Ve(
                  e,
                  t,
                  k,
                  j,
                  l,
                  I
                );
            }
        return;
      default:
        if (Uu(t)) {
          for (var xe in n)
            j = n[xe], n.hasOwnProperty(xe) && j !== void 0 && !l.hasOwnProperty(xe) && zf(
              e,
              t,
              xe,
              void 0,
              l,
              j
            );
          for (V in l)
            j = l[V], I = n[V], !l.hasOwnProperty(V) || j === I || j === void 0 && I === void 0 || zf(
              e,
              t,
              V,
              j,
              l,
              I
            );
          return;
        }
    }
    for (var H in n)
      j = n[H], n.hasOwnProperty(H) && j != null && !l.hasOwnProperty(H) && Ve(e, t, H, null, l, j);
    for (Q in l)
      j = l[Q], I = n[Q], !l.hasOwnProperty(Q) || j === I || j == null && I == null || Ve(e, t, Q, j, l, I);
  }
  function dg(e) {
    switch (e) {
      case "css":
      case "script":
      case "font":
      case "img":
      case "image":
      case "input":
      case "link":
        return !0;
      default:
        return !1;
    }
  }
  function X1() {
    if (typeof performance.getEntriesByType == "function") {
      for (var e = 0, t = 0, n = performance.getEntriesByType("resource"), l = 0; l < n.length; l++) {
        var r = n[l], u = r.transferSize, p = r.initiatorType, S = r.duration;
        if (u && S && dg(p)) {
          for (p = 0, S = r.responseEnd, l += 1; l < n.length; l++) {
            var O = n[l], k = O.startTime;
            if (k > S) break;
            var V = O.transferSize, Q = O.initiatorType;
            V && dg(Q) && (O = O.responseEnd, p += V * (O < S ? 1 : (S - k) / (O - k)));
          }
          if (--l, t += 8 * (u + p) / (r.duration / 1e3), e++, 10 < e) break;
        }
      }
      if (0 < e) return t / e / 1e6;
    }
    return navigator.connection && (e = navigator.connection.downlink, typeof e == "number") ? e : 5;
  }
  var Uf = null, jf = null;
  function Or(e) {
    return e.nodeType === 9 ? e : e.ownerDocument;
  }
  function mg(e) {
    switch (e) {
      case "http://www.w3.org/2000/svg":
        return 1;
      case "http://www.w3.org/1998/Math/MathML":
        return 2;
      default:
        return 0;
    }
  }
  function vg(e, t) {
    if (e === 0)
      switch (t) {
        case "svg":
          return 1;
        case "math":
          return 2;
        default:
          return 0;
      }
    return e === 1 && t === "foreignObject" ? 0 : e;
  }
  function pg(e, t, n, l) {
    return n = Or(
      n
    ).createElement(e), n[yt] = l, n[Ut] = t, xt(n, e, t), mt(n), n;
  }
  function Lf(e, t) {
    return e === "textarea" || e === "noscript" || typeof t.children == "string" || typeof t.children == "number" || typeof t.children == "bigint" || typeof t.dangerouslySetInnerHTML == "object" && t.dangerouslySetInnerHTML !== null && t.dangerouslySetInnerHTML.__html != null;
  }
  var Hf = null;
  function K1() {
    var e = window.event;
    return e && e.type === "popstate" ? e === Hf ? !1 : (Hf = e, !0) : (Hf = null, !1);
  }
  var Bf = typeof setTimeout == "function" ? setTimeout : void 0, Q1 = typeof clearTimeout == "function" ? clearTimeout : void 0, hg = typeof Promise == "function" ? Promise : void 0, gg = typeof requestAnimationFrame == "function" ? requestAnimationFrame : Bf, Z1 = typeof queueMicrotask == "function" ? queueMicrotask : typeof hg < "u" ? function(e) {
    return hg.resolve(null).then(e).catch(F1);
  } : Bf;
  function F1(e) {
    setTimeout(function() {
      throw e;
    });
  }
  function Ul(e) {
    return e === "head";
  }
  function yg(e, t) {
    var n = t, l = 0;
    do {
      var r = n.nextSibling;
      if (e.removeChild(n), r && r.nodeType === 8)
        if (n = r.data, n === "/$" || n === "/&") {
          if (l === 0) {
            e.removeChild(r), _o(t);
            return;
          }
          l--;
        } else if (n === "$" || n === "$?" || n === "$~" || n === "$!" || n === "&")
          l++;
        else if (n === "html")
          Xf(
            e.ownerDocument.documentElement
          );
        else if (n === "head") {
          n = e.ownerDocument.head, Xf(n);
          for (var u = n.firstChild; u; ) {
            var p = u.nextSibling, S = u.nodeName;
            u[qo] || S === "SCRIPT" || S === "STYLE" || S === "LINK" && u.rel.toLowerCase() === "stylesheet" || n.removeChild(u), u = p;
          }
        } else
          n === "body" && Xf(e.ownerDocument.body);
      n = r;
    } while (n);
    _o(t);
  }
  function bg(e, t) {
    var n = e;
    e = 0;
    do {
      var l = n.nextSibling;
      if (n.nodeType === 1 ? t ? (n._stashedDisplay = n.style.display, n.style.display = "none") : (n.style.display = n._stashedDisplay || "", n.getAttribute("style") === "" && n.removeAttribute("style")) : n.nodeType === 3 && (t ? (n._stashedText = n.nodeValue, n.nodeValue = "") : n.nodeValue = n._stashedText || ""), l && l.nodeType === 8)
        if (n = l.data, n === "/$") {
          if (e === 0) break;
          e--;
        } else
          n !== "$" && n !== "$?" && n !== "$~" && n !== "$!" || e++;
      n = l;
    } while (n);
  }
  function Sg(e, t, n) {
    if (t = CSS.escape(t) !== t ? "r-" + btoa(t).replace(/=/g, "") : t, e.style.viewTransitionName = t, n != null && (e.style.viewTransitionClass = n), n = getComputedStyle(e), n.display === "inline") {
      if (t = e.getClientRects(), t.length === 1) var l = 1;
      else
        for (var r = l = 0; r < t.length; r++) {
          var u = t[r];
          0 < u.width && 0 < u.height && l++;
        }
      l === 1 && (e = e.style, e.display = t.length === 1 ? "inline-block" : "block", e.marginTop = "-" + n.paddingTop, e.marginBottom = "-" + n.paddingBottom);
    }
  }
  function Eg(e, t) {
    e = e.style, t = t.style;
    var n = t != null ? t.hasOwnProperty("viewTransitionName") ? t.viewTransitionName : t.hasOwnProperty("view-transition-name") ? t["view-transition-name"] : null : null;
    e.viewTransitionName = n == null || typeof n == "boolean" ? "" : ("" + n).trim(), n = t != null ? t.hasOwnProperty("viewTransitionClass") ? t.viewTransitionClass : t.hasOwnProperty("view-transition-class") ? t["view-transition-class"] : null : null, e.viewTransitionClass = n == null || typeof n == "boolean" ? "" : ("" + n).trim(), e.display === "inline-block" && (t == null ? e.display = e.margin = "" : (n = t.display, e.display = n == null || typeof n == "boolean" ? "" : n, n = t.margin, n != null ? e.margin = n : (n = t.hasOwnProperty("marginTop") ? t.marginTop : t["margin-top"], e.marginTop = n == null || typeof n == "boolean" ? "" : n, t = t.hasOwnProperty("marginBottom") ? t.marginBottom : t["margin-bottom"], e.marginBottom = t == null || typeof t == "boolean" ? "" : t)));
  }
  function $1(e, t, n) {
    return n = n.ownerDocument.defaultView, {
      rect: e,
      abs: t.position === "absolute" || t.position === "fixed",
      clip: t.clipPath !== "none" || t.overflow !== "visible" || t.filter !== "none" || t.mask !== "none" || t.mask !== "none" || t.borderRadius !== "0px",
      view: 0 <= e.bottom && 0 <= e.right && e.top <= n.innerHeight && e.left <= n.innerWidth
    };
  }
  function kf(e) {
    var t = e.getBoundingClientRect(), n = getComputedStyle(e);
    return $1(t, n, e);
  }
  function J1(e) {
    return e.documentElement.clientHeight;
  }
  function W1(e) {
    this.addEventListener("load", e), this.addEventListener("error", e);
  }
  function ex(e, t, n, l, r, u, p, S, O) {
    var k = t.nodeType === 9 ? t : t.ownerDocument;
    try {
      var V = k.startViewTransition({
        update: function() {
          var j = k.defaultView, I = j.navigation && j.navigation.transition, ue = k.fonts.status;
          l();
          var pe = [];
          if (ue === "loaded" && (J1(k), k.fonts.status === "loading" && pe.push(k.fonts.ready)), ue = pe.length, e !== null)
            for (var xe = e.suspenseyImages, H = 0, D = 0; D < xe.length; D++) {
              var G = xe[D];
              if (!G.complete) {
                var K = G.getBoundingClientRect();
                if (0 < K.bottom && 0 < K.right && K.top < j.innerHeight && K.left < j.innerWidth) {
                  if (H += Ig(G), H > Cc) {
                    pe.length = ue;
                    break;
                  }
                  G = new Promise(
                    W1.bind(G)
                  ), pe.push(G);
                }
              }
            }
          if (0 < pe.length)
            return j = Promise.race([
              Promise.all(pe),
              new Promise(function(fe) {
                return setTimeout(fe, 500);
              })
            ]).then(r, r), (I ? Promise.allSettled([I.finished, j]) : j).then(u, u);
          if (r(), I)
            return I.finished.then(
              u,
              u
            );
          u();
        },
        types: n
      });
      k.__reactViewTransition = V;
      var Q = [];
      return V.ready.then(
        function() {
          for (var j = k.documentElement.getAnimations({
            subtree: !0
          }), I = 0; I < j.length; I++) {
            var ue = j[I], pe = ue.effect, xe = pe.pseudoElement;
            if (xe != null && xe.startsWith("::view-transition")) {
              Q.push(ue), ue = pe.getKeyframes();
              for (var H = xe = void 0, D = !0, G = 0; G < ue.length; G++) {
                var K = ue[G], fe = K.width;
                if (xe === void 0) xe = fe;
                else if (xe !== fe) {
                  D = !1;
                  break;
                }
                if (fe = K.height, H === void 0) H = fe;
                else if (H !== fe) {
                  D = !1;
                  break;
                }
                delete K.width, delete K.height, K.transform === "none" && delete K.transform;
              }
              D && xe !== void 0 && H !== void 0 && (pe.setKeyframes(ue), D = getComputedStyle(
                pe.target,
                pe.pseudoElement
              ), D.width !== xe || D.height !== H) && (D = ue[0], D.width = xe, D.height = H, D = ue[ue.length - 1], D.width = xe, D.height = H, pe.setKeyframes(ue));
            }
          }
          p();
        },
        function(j) {
          k.__reactViewTransition === V && (k.__reactViewTransition = null);
          try {
            typeof j == "object" && j !== null && j.name === "InvalidStateError" && (j.message === "View transition was skipped because document visibility state is hidden." || j.message === "Skipping view transition because document visibility state has become hidden." || j.message === "Skipping view transition because viewport size changed." || j.message === "Transition was aborted because of invalid state") && (j = null), j !== null && O(j);
          } finally {
            l(), r(), p();
          }
        }
      ), V.finished.finally(function() {
        for (var j = 0; j < Q.length; j++)
          Q[j].cancel();
        k.__reactViewTransition === V && (k.__reactViewTransition = null), S();
      }), V;
    } catch {
      return l(), r(), p(), null;
    }
  }
  function wa(e, t) {
    this._scope = document.documentElement, this._selector = "::view-transition-" + e + "(" + t + ")";
  }
  wa.prototype.animate = function(e, t) {
    return t = typeof t == "number" ? { duration: t } : B({}, t), t.pseudoElement = this._selector, this._scope.animate(e, t);
  }, wa.prototype.getAnimations = function() {
    for (var e = this._scope, t = this._selector, n = e.getAnimations({ subtree: !0 }), l = [], r = 0; r < n.length; r++) {
      var u = n[r].effect;
      u !== null && u.target === e && u.pseudoElement === t && l.push(n[r]);
    }
    return l;
  }, wa.prototype.getComputedStyle = function() {
    return getComputedStyle(this._scope, this._selector);
  };
  function Cg(e) {
    return {
      name: e,
      group: new wa("group", e),
      imagePair: new wa("image-pair", e),
      old: new wa("old", e),
      new: new wa("new", e)
    };
  }
  function Jt(e) {
    this._fragmentFiber = e, this._observers = this._eventListeners = null;
  }
  Jt.prototype.addEventListener = function(e, t, n) {
    var l = null, r = null;
    if (!(n != null && typeof n != "boolean" && (l = n.signal || null, l !== null && l.aborted))) {
      this._eventListeners === null && (this._eventListeners = []);
      var u = this._eventListeners;
      if (wg(u, e, t, n) === -1) {
        var p = this, S = t;
        n != null && typeof n != "boolean" && n.once === !0 && (S = function(O) {
          p.removeEventListener(
            e,
            t,
            n
          ), typeof t == "function" ? t.call(this, O) : t.handleEvent(O);
        }), l !== null && (r = p.removeEventListener.bind(
          p,
          e,
          t,
          n
        ), l.addEventListener("abort", r, { once: !0 }), r = l.removeEventListener.bind(l, "abort", r)), l = So(n), u.push({
          type: e,
          listener: t,
          optionsOrUseCapture: n,
          attachedListener: S,
          cleanup: r
        }), h(
          this._fragmentFiber.child,
          !1,
          tx,
          e,
          S,
          l
        );
      }
      this._eventListeners = u;
    }
  };
  function tx(e, t, n, l) {
    return C(e).addEventListener(
      t,
      n,
      l
    ), !1;
  }
  Jt.prototype.removeEventListener = function(e, t, n) {
    var l = this._eventListeners;
    if (l !== null && (t = wg(
      l,
      e,
      t,
      n
    ), t !== -1)) {
      var r = l[t];
      n = r.attachedListener;
      var u = r.cleanup;
      r = So(r.optionsOrUseCapture), h(
        this._fragmentFiber.child,
        !1,
        nx,
        e,
        n,
        r
      ), l.splice(t, 1), u !== null && u();
    }
  };
  function nx(e, t, n, l) {
    return C(e).removeEventListener(
      t,
      n,
      l
    ), !1;
  }
  function So(e) {
    return e != null && typeof e != "boolean" && (e.once === !0 || e.signal instanceof AbortSignal) ? { capture: e.capture, passive: e.passive } : e;
  }
  function xg(e) {
    return e == null ? "c=0" : typeof e == "boolean" ? "c=" + (e ? "1" : "0") : "c=" + (e.capture ? "1" : "0");
  }
  function wg(e, t, n, l) {
    if (e.length === 0) return -1;
    l = xg(l);
    for (var r = 0; r < e.length; r++) {
      var u = e[r];
      if (u.type === t && u.listener === n && xg(u.optionsOrUseCapture) === l)
        return r;
    }
    return -1;
  }
  Jt.prototype.dispatchEvent = function(e) {
    var t = E(
      this._fragmentFiber
    );
    if (t === null) return !0;
    t = C(t);
    var n = this._eventListeners;
    if (n !== null && 0 < n.length || !e.bubbles) {
      var l = t.nodeType === 9 ? t.createComment("") : document.createTextNode("");
      if (n)
        for (var r = 0; r < n.length; r++) {
          var u = n[r];
          l.addEventListener(
            u.type,
            u.attachedListener,
            So(u.optionsOrUseCapture)
          );
        }
      if (t.appendChild(l), e = l.dispatchEvent(e), n)
        for (r = 0; r < n.length; r++)
          u = n[r], l.removeEventListener(
            u.type,
            u.attachedListener,
            So(u.optionsOrUseCapture)
          );
      return t.removeChild(l), e;
    }
    return t.dispatchEvent(e);
  }, Jt.prototype.focus = function(e) {
    h(
      this._fragmentFiber.child,
      !0,
      Tg,
      e,
      void 0,
      void 0
    );
  };
  function Tg(e, t) {
    return e.tag === 6 ? !1 : (e = C(e), vx(e, t));
  }
  Jt.prototype.focusLast = function(e) {
    var t = [];
    h(
      this._fragmentFiber.child,
      !0,
      Pf,
      t,
      void 0,
      void 0
    );
    for (var n = t.length - 1; 0 <= n && !Tg(t[n], e); n--) ;
  };
  function Pf(e, t) {
    return t.push(e), !1;
  }
  Jt.prototype.blur = function() {
    var e = E(
      this._fragmentFiber
    );
    e !== null && (e = C(e), e = Or(e).activeElement, e !== null && h(
      this._fragmentFiber.child,
      !1,
      lx,
      e,
      void 0,
      void 0
    ));
  };
  function lx(e, t) {
    return e.tag === 6 ? !1 : (e = C(e), e === t || e.contains(t) ? (t.blur(), !0) : !1);
  }
  Jt.prototype.observeUsing = function(e) {
    this._observers === null && (this._observers = /* @__PURE__ */ new Set()), this._observers.add(e), h(
      this._fragmentFiber.child,
      !1,
      ax,
      e,
      void 0,
      void 0
    );
  };
  function ax(e, t) {
    return e.tag === 6 || (e = C(e), t.observe(e)), !1;
  }
  Jt.prototype.unobserveUsing = function(e) {
    var t = this._observers;
    if (t !== null && t.has(e)) {
      t.delete(e), h(
        this._fragmentFiber.child,
        !1,
        ox,
        e,
        void 0,
        void 0
      );
      for (var n = t = 0; n < yn.length; n++) {
        var l = yn[n];
        l.fragmentInstance === this && l.observer === e ? e.unobserve(l.instance) : yn[t++] = l;
      }
      yn.length = t;
    }
  };
  function ox(e, t) {
    return e.tag === 6 || (e = C(e), t.unobserve(e)), !1;
  }
  var yn = [], Gf = !1;
  function rx(e, t, n) {
    yn.push({
      fragmentInstance: e,
      observer: t,
      instance: n
    }), Gf || (Gf = !0, px(function() {
      Gf = !1;
      var l = yn;
      yn = [];
      for (var r = 0; r < l.length; r++) {
        var u = l[r];
        u.observer.unobserve(u.instance);
      }
    }));
  }
  Jt.prototype.getClientRects = function() {
    var e = [];
    return h(
      this._fragmentFiber.child,
      !1,
      ix,
      e,
      void 0,
      void 0
    ), e;
  };
  function ix(e, t) {
    if (e.tag === 6) {
      e = e.stateNode;
      var n = e.ownerDocument.createRange();
      n.selectNodeContents(e), t.push.apply(t, n.getClientRects());
    } else
      e = C(e), t.push.apply(t, e.getClientRects());
    return !1;
  }
  Jt.prototype.getRootNode = function(e) {
    var t = E(
      this._fragmentFiber
    );
    return t === null ? this : C(t).getRootNode(e);
  }, Jt.prototype.compareDocumentPosition = function(e) {
    var t = E(
      this._fragmentFiber
    );
    if (t === null) return Node.DOCUMENT_POSITION_DISCONNECTED;
    var n = [];
    h(
      this._fragmentFiber.child,
      !1,
      Pf,
      n,
      void 0,
      void 0
    );
    var l = C(t);
    if (n.length === 0) {
      if (n = l, x(this._fragmentFiber)) {
        e: {
          for (t = this._fragmentFiber.return; t !== null; ) {
            if (t.tag === 4) {
              t = t.stateNode.containerInfo;
              break e;
            }
            if (t.tag === 3 || t.tag === 5 || t.tag === 27)
              break;
            t = t.return;
          }
          t = null;
        }
        t != null && (n = t);
      }
      t = this._fragmentFiber;
      var r = l = n.compareDocumentPosition(e);
      return n === e ? r = Node.DOCUMENT_POSITION_CONTAINS : l & Node.DOCUMENT_POSITION_CONTAINED_BY && (n = T(t)[1], n === null ? r = Node.DOCUMENT_POSITION_PRECEDING : (e = C(n).compareDocumentPosition(
        e
      ), r = e === 0 || e & Node.DOCUMENT_POSITION_FOLLOWING ? Node.DOCUMENT_POSITION_FOLLOWING : Node.DOCUMENT_POSITION_PRECEDING)), r |= Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC;
    }
    t = C(n[0]), r = C(n[n.length - 1]);
    var u = x(this._fragmentFiber) ? t.parentElement : l;
    if (u == null)
      return Node.DOCUMENT_POSITION_DISCONNECTED;
    l = u.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_CONTAINED_BY, u = u.compareDocumentPosition(r) & Node.DOCUMENT_POSITION_CONTAINED_BY;
    var p = t.compareDocumentPosition(e), S = r.compareDocumentPosition(e), O = p & Node.DOCUMENT_POSITION_CONTAINED_BY || S & Node.DOCUMENT_POSITION_CONTAINED_BY;
    return S = l && u && p & Node.DOCUMENT_POSITION_FOLLOWING && S & Node.DOCUMENT_POSITION_PRECEDING, t = l && t === e || u && r === e || O || S ? Node.DOCUMENT_POSITION_CONTAINED_BY : !l && t === e || !u && r === e ? Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC : p, t & Node.DOCUMENT_POSITION_DISCONNECTED || t & Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC || cx(
      t,
      this._fragmentFiber,
      n[0],
      n[n.length - 1],
      e
    ) ? t : Node.DOCUMENT_POSITION_IMPLEMENTATION_SPECIFIC;
  };
  function cx(e, t, n, l, r) {
    var u = la(r);
    if (e & Node.DOCUMENT_POSITION_CONTAINED_BY) {
      if (n = !!u)
        e: {
          for (; u !== null; ) {
            if (u.tag === 7 && (u === t || u.alternate === t)) {
              n = !0;
              break e;
            }
            u = u.return;
          }
          n = !1;
        }
      return n;
    }
    if (e & Node.DOCUMENT_POSITION_CONTAINS) {
      if (u === null)
        return u = r.ownerDocument, r === u || r === u.documentElement || r === u.body;
      e: {
        for (u = t, t = E(t); u !== null; ) {
          if (!(u.tag !== 5 && u.tag !== 3 && u.tag !== 27 || u !== t && u.alternate !== t)) {
            u = !0;
            break e;
          }
          u = u.return;
        }
        u = !1;
      }
      return u;
    }
    return e & Node.DOCUMENT_POSITION_PRECEDING ? ((t = !!u) && !(t = u === n) && (t = P(
      n,
      u,
      q
    ), t === null ? t = !1 : (h(
      t,
      !0,
      R,
      u,
      n
    ), u = _, _ = null, t = u !== null)), t) : e & Node.DOCUMENT_POSITION_FOLLOWING ? ((t = !!u) && !(t = u === l) && (t = P(
      l,
      u,
      q
    ), t === null ? t = !1 : (h(
      t,
      !0,
      N,
      u,
      l
    ), u = _, A = _ = null, t = u !== null)), t) : !1;
  }
  function _g(e, t) {
    var n = e.ownerDocument.createRange();
    n.selectNodeContents(e), e = n.getBoundingClientRect(), window.scrollTo(
      window.scrollX + e.left,
      t ? window.scrollY + e.top : window.scrollY + e.bottom - window.innerHeight
    );
  }
  Jt.prototype.scrollIntoView = function(e) {
    if (typeof e == "object") throw Error(c(566));
    var t = [];
    h(
      this._fragmentFiber.child,
      !1,
      Pf,
      t,
      void 0,
      void 0
    );
    var n = e !== !1;
    if (t.length === 0) {
      var l = T(
        this._fragmentFiber
      );
      if (l = n ? l[1] || l[0] || E(this._fragmentFiber) : l[0] || l[1], l === null) return;
      if (l.tag === 6) {
        e = C(l), _g(e, n);
        return;
      }
      if (l = C(l), l.nodeType !== 9) {
        if (l.nodeType === 11) {
          n = "host" in l ? l.host : null, n !== null && n.scrollIntoView(e);
          return;
        }
        l.scrollIntoView(e);
      }
    }
    for (l = n ? t.length - 1 : 0; l !== (n ? -1 : t.length); ) {
      var r = t[l];
      r.tag === 6 ? (r = C(r), _g(r, n)) : C(r).scrollIntoView(e), l += n ? -1 : 1;
    }
  };
  function ux(e, t) {
    return e = C(e), Og(e, t), !1;
  }
  function Og(e, t) {
    e.reactFragments == null && (e.reactFragments = /* @__PURE__ */ new Set()), e.reactFragments.add(t);
  }
  function Rg(e, t) {
    var n = t._eventListeners;
    if (n !== null)
      for (var l = 0; l < n.length; l++) {
        var r = n[l];
        e.addEventListener(
          r.type,
          r.attachedListener,
          So(r.optionsOrUseCapture)
        );
      }
    e.nodeType !== 3 && (n = t._observers, n !== null && n.forEach(function(u) {
      for (var p = 0, S = 0; S < yn.length; S++) {
        var O = yn[S];
        (O.fragmentInstance !== t || O.observer !== u || O.instance !== e) && (yn[p++] = O);
      }
      yn.length = p, u.observe(e);
    }), Og(e, t));
  }
  function sx(e, t) {
    var n = t._eventListeners;
    if (n !== null)
      for (var l = 0; l < n.length; l++) {
        var r = n[l];
        e.removeEventListener(
          r.type,
          r.attachedListener,
          So(r.optionsOrUseCapture)
        );
      }
    e.nodeType !== 3 && (n = t._observers, n !== null && n.forEach(function(u) {
      typeof u.rootMargin == "string" ? rx(
        t,
        u,
        e
      ) : u.unobserve(e);
    }), e.reactFragments != null && e.reactFragments.delete(t));
  }
  function If(e) {
    var t = e.firstChild;
    for (t && t.nodeType === 10 && (t = t.nextSibling); t; ) {
      var n = t;
      switch (t = t.nextSibling, n.nodeName) {
        case "HTML":
        case "HEAD":
        case "BODY":
          If(n), si(n);
          continue;
        case "SCRIPT":
        case "STYLE":
          continue;
        case "LINK":
          if (n.rel.toLowerCase() === "stylesheet") continue;
      }
      e.removeChild(n);
    }
  }
  function fx(e, t, n, l) {
    for (; e.nodeType === 1; ) {
      var r = n;
      if (e.nodeName.toLowerCase() !== t.toLowerCase()) {
        if (!l && (e.nodeName !== "INPUT" || e.type !== "hidden"))
          break;
      } else if (l) {
        if (!e[qo])
          switch (t) {
            case "meta":
              if (!e.hasAttribute("itemprop")) break;
              return e;
            case "link":
              if (u = e.getAttribute("rel"), u === "stylesheet" && e.hasAttribute("data-precedence"))
                break;
              if (u !== r.rel || e.getAttribute("href") !== (r.href == null || r.href === "" ? null : r.href) || e.getAttribute("crossorigin") !== (r.crossOrigin == null ? null : r.crossOrigin) || e.getAttribute("title") !== (r.title == null ? null : r.title))
                break;
              return e;
            case "style":
              if (e.hasAttribute("data-precedence")) break;
              return e;
            case "script":
              if (u = e.getAttribute("src"), (u !== (r.src == null ? null : r.src) || e.getAttribute("type") !== (r.type == null ? null : r.type) || e.getAttribute("crossorigin") !== (r.crossOrigin == null ? null : r.crossOrigin)) && u && e.hasAttribute("async") && !e.hasAttribute("itemprop"))
                break;
              return e;
            default:
              return e;
          }
      } else if (t === "input" && e.type === "hidden") {
        var u = r.name == null ? null : "" + r.name;
        if (r.type === "hidden" && e.getAttribute("name") === u)
          return e;
      } else return e;
      if (e = un(e.nextSibling), e === null) break;
    }
    return null;
  }
  function dx(e, t, n) {
    if (t === "") return null;
    for (; e.nodeType !== 3; )
      if ((e.nodeType !== 1 || e.nodeName !== "INPUT" || e.type !== "hidden") && !n || (e = un(e.nextSibling), e === null)) return null;
    return e;
  }
  function Ag(e, t) {
    for (; e.nodeType !== 8; )
      if ((e.nodeType !== 1 || e.nodeName !== "INPUT" || e.type !== "hidden") && !t || (e = un(e.nextSibling), e === null)) return null;
    return e;
  }
  function Vf(e) {
    return e.data === "$?" || e.data === "$~";
  }
  function Yf(e) {
    return e.data === "$!" || e.data === "$?" && e.ownerDocument.readyState !== "loading";
  }
  function mx(e, t) {
    var n = e.ownerDocument;
    if (e.data === "$~") e._reactRetry = t;
    else if (e.data !== "$?" || n.readyState !== "loading")
      t();
    else {
      var l = function() {
        t(), n.removeEventListener("DOMContentLoaded", l);
      };
      n.addEventListener("DOMContentLoaded", l), e._reactRetry = l;
    }
  }
  function un(e) {
    for (; e != null; e = e.nextSibling) {
      var t = e.nodeType;
      if (t === 1 || t === 3) break;
      if (t === 8) {
        if (t = e.data, t === "$" || t === "$!" || t === "$?" || t === "$~" || t === "&" || t === "F!" || t === "F")
          break;
        if (t === "/$" || t === "/&") return null;
      }
    }
    return e;
  }
  var qf = null;
  function Ng(e) {
    e = e.nextSibling;
    for (var t = 0; e; ) {
      if (e.nodeType === 8) {
        var n = e.data;
        if (n === "/$" || n === "/&") {
          if (t === 0)
            return un(e.nextSibling);
          t--;
        } else
          n !== "$" && n !== "$!" && n !== "$?" && n !== "$~" && n !== "&" || t++;
      }
      e = e.nextSibling;
    }
    return null;
  }
  function Mg(e) {
    e = e.previousSibling;
    for (var t = 0; e; ) {
      if (e.nodeType === 8) {
        var n = e.data;
        if (n === "$" || n === "$!" || n === "$?" || n === "$~" || n === "&") {
          if (t === 0) return e;
          t--;
        } else n !== "/$" && n !== "/&" || t++;
      }
      e = e.previousSibling;
    }
    return null;
  }
  function vx(e, t) {
    function n() {
      l = !0;
    }
    if (e.ownerDocument.activeElement === e) return !0;
    var l = !1;
    try {
      e.ownerDocument.addEventListener("focus", n, !0), (e.focus || HTMLElement.prototype.focus).call(e, t);
    } finally {
      e.ownerDocument.removeEventListener("focus", n, !0);
    }
    return l;
  }
  function px(e) {
    gg(function() {
      gg(function(t) {
        return e(t);
      });
    });
  }
  function Dg(e, t, n) {
    switch (t = Or(n), e) {
      case "html":
        if (e = t.documentElement, !e) throw Error(c(452));
        return e;
      case "head":
        if (e = t.head, !e) throw Error(c(453));
        return e;
      case "body":
        if (e = t.body, !e) throw Error(c(454));
        return e;
      default:
        throw Error(c(451));
    }
  }
  function zg(e, t, n) {
    for (var l in n) {
      var r = n[l];
      n.hasOwnProperty(l) && r != null && Ve(e, t, l, null, Y1, r);
    }
    n.dangerouslySetInnerHTML != null && (e.textContent = ""), e.onclick === Cn && (e.onclick = null), si(e);
  }
  function Xf(e) {
    for (var t = e.attributes; t.length; )
      e.removeAttributeNode(t[0]);
    si(e);
  }
  var sn = /* @__PURE__ */ new Map(), Ug = /* @__PURE__ */ new Set();
  function Rr(e) {
    if (typeof e.getRootNode == "function") {
      var t = e.getRootNode();
      if (t.nodeType === 9 || t.nodeType === 11) return t;
    }
    return e.nodeType === 9 ? e : e.ownerDocument;
  }
  var tl = se.d;
  se.d = {
    f: hx,
    r: gx,
    D: yx,
    C: bx,
    L: Sx,
    m: Ex,
    X: xx,
    S: Cx,
    M: wx
  };
  function hx() {
    var e = tl.f(), t = mc();
    return e || t;
  }
  function gx(e) {
    var t = Ba(e);
    t !== null && t.tag === 5 && t.type === "form" ? Lp(t) : tl.r(e);
  }
  var Eo = typeof document > "u" ? null : document;
  function jg(e, t, n) {
    var l = Eo;
    if (l && typeof t == "string" && t) {
      var r = tn(t);
      r = 'link[rel="' + e + '"][href="' + r + '"]', typeof n == "string" && (r += '[crossorigin="' + n + '"]'), Ug.has(r) || (Ug.add(r), e = { rel: e, crossOrigin: n, href: t }, l.querySelector(r) === null && (t = l.createElement("link"), xt(t, "link", e), mt(t), l.head.appendChild(t)));
    }
  }
  function yx(e) {
    tl.D(e), jg("dns-prefetch", e, null);
  }
  function bx(e, t) {
    tl.C(e, t), jg("preconnect", e, t);
  }
  function Sx(e, t, n) {
    tl.L(e, t, n);
    var l = Eo;
    if (l && e && t) {
      var r = 'link[rel="preload"][as="' + tn(t) + '"]';
      t === "image" && n && n.imageSrcSet ? (r += '[imagesrcset="' + tn(
        n.imageSrcSet
      ) + '"]', typeof n.imageSizes == "string" && (r += '[imagesizes="' + tn(
        n.imageSizes
      ) + '"]')) : r += '[href="' + tn(e) + '"]';
      var u = r;
      switch (t) {
        case "style":
          u = Co(e);
          break;
        case "script":
          u = xo(e);
      }
      if (!(sn.has(u) || (e = B(
        {
          rel: "preload",
          href: t === "image" && n && n.imageSrcSet ? void 0 : e,
          as: t
        },
        n
      ), sn.set(u, e), l.querySelector(r) !== null || t === "style" && l.querySelector(Ar(u)) || t === "script" && l.querySelector(Nr(u))))) {
        var p = l.createElement("link");
        xt(p, "link", e), t === "style" && (p[ui] = !0, p.onload = p.onerror = function() {
          Qm(p);
        }), mt(p), l.head.appendChild(p);
      }
    }
  }
  function Ex(e, t) {
    tl.m(e, t);
    var n = Eo;
    if (n && e) {
      var l = t && typeof t.as == "string" ? t.as : "script", r = 'link[rel="modulepreload"][as="' + tn(l) + '"][href="' + tn(e) + '"]', u = r;
      switch (l) {
        case "audioworklet":
        case "paintworklet":
        case "serviceworker":
        case "sharedworker":
        case "worker":
        case "script":
          u = xo(e);
      }
      if (!sn.has(u) && (e = B({ rel: "modulepreload", href: e }, t), sn.set(u, e), n.querySelector(r) === null)) {
        switch (l) {
          case "audioworklet":
          case "paintworklet":
          case "serviceworker":
          case "sharedworker":
          case "worker":
          case "script":
            if (n.querySelector(Nr(u)))
              return;
        }
        l = n.createElement("link"), xt(l, "link", e), mt(l), n.head.appendChild(l);
      }
    }
  }
  function Cx(e, t, n) {
    tl.S(e, t, n);
    var l = Eo;
    if (l && e) {
      var r = ka(l).hoistableStyles, u = Co(e);
      t = t || "default";
      var p = r.get(u);
      if (!p) {
        var S = { loading: 0, preload: null };
        if (p = l.querySelector(
          Ar(u)
        ))
          S.loading = 5;
        else {
          e = B(
            { rel: "stylesheet", href: e, "data-precedence": t },
            n
          ), (n = sn.get(u)) && Kf(e, n);
          var O = p = l.createElement("link");
          mt(O), xt(O, "link", e), O._p = new Promise(function(k, V) {
            O.onload = k, O.onerror = V;
          }), O.addEventListener("load", function() {
            S.loading |= 1;
          }), O.addEventListener("error", function() {
            S.loading |= 2;
          }), S.loading |= 4, Sc(p, t, l);
        }
        p = {
          type: "stylesheet",
          instance: p,
          count: 1,
          state: S
        }, r.set(u, p);
      }
    }
  }
  function xx(e, t) {
    tl.X(e, t);
    var n = Eo;
    if (n && e) {
      var l = ka(n).hoistableScripts, r = xo(e), u = l.get(r);
      u || (u = n.querySelector(Nr(r)), u || (e = B({ src: e, async: !0 }, t), (t = sn.get(r)) && Qf(e, t), u = n.createElement("script"), mt(u), xt(u, "link", e), n.head.appendChild(u)), u = {
        type: "script",
        instance: u,
        count: 1,
        state: null
      }, l.set(r, u));
    }
  }
  function wx(e, t) {
    tl.M(e, t);
    var n = Eo;
    if (n && e) {
      var l = ka(n).hoistableScripts, r = xo(e), u = l.get(r);
      u || (u = n.querySelector(Nr(r)), u || (e = B({ src: e, async: !0, type: "module" }, t), (t = sn.get(r)) && Qf(e, t), u = n.createElement("script"), mt(u), xt(u, "link", e), n.head.appendChild(u)), u = {
        type: "script",
        instance: u,
        count: 1,
        state: null
      }, l.set(r, u));
    }
  }
  function Lg(e, t, n, l) {
    var r = (r = fl.current) ? Rr(r) : null;
    if (!r) throw Error(c(446));
    switch (e) {
      case "meta":
      case "title":
        return null;
      case "style":
        return typeof n.precedence == "string" && typeof n.href == "string" ? (n = Co(n.href), t = ka(
          r
        ).hoistableStyles, l = t.get(n), l || (l = {
          type: "style",
          instance: null,
          count: 0,
          state: null
        }, t.set(n, l)), l) : { type: "void", instance: null, count: 0, state: null };
      case "link":
        if (n.rel === "stylesheet" && typeof n.href == "string" && typeof n.precedence == "string") {
          e = Co(n.href);
          var u = ka(
            r
          ).hoistableStyles, p = u.get(e);
          if (p || (r = r.ownerDocument || r, p = {
            type: "stylesheet",
            instance: null,
            count: 0,
            state: { loading: 0, preload: null }
          }, u.set(e, p), (u = r.querySelector(
            Ar(e)
          )) ? u._p || (p.instance = u, p.state.loading = 5) : (u = sn.get(e), u || (u = {
            rel: "preload",
            as: "style",
            href: n.href,
            crossOrigin: n.crossOrigin,
            integrity: n.integrity,
            media: n.media,
            hrefLang: n.hrefLang,
            referrerPolicy: n.referrerPolicy
          }, sn.set(e, u)), Tx(
            r,
            e,
            u,
            p.state
          ))), t && l === null)
            throw Error(c(528, ""));
          return p;
        }
        if (t && l !== null)
          throw Error(c(529, ""));
        return null;
      case "script":
        return t = n.async, n = n.src, typeof n == "string" && t && typeof t != "function" && typeof t != "symbol" ? (n = xo(n), t = ka(
          r
        ).hoistableScripts, l = t.get(n), l || (l = {
          type: "script",
          instance: null,
          count: 0,
          state: null
        }, t.set(n, l)), l) : { type: "void", instance: null, count: 0, state: null };
      default:
        throw Error(c(444, e));
    }
  }
  function Co(e) {
    return 'href="' + tn(e) + '"';
  }
  function Ar(e) {
    return 'link[rel="stylesheet"][' + e + "]";
  }
  function Hg(e) {
    return B({}, e, {
      "data-precedence": e.precedence,
      precedence: null
    });
  }
  function Tx(e, t, n, l) {
    if (t = e.querySelector(
      'link[rel="preload"][as="style"][' + t + "]"
    )) {
      if (t[ui] !== !0) {
        l.loading = 1;
        return;
      }
    } else
      t = e.createElement("link"), t[ui] = !0, t.onload = t.onerror = Qm.bind(null, t), xt(t, "link", n), mt(t), e.head.appendChild(t);
    l.preload = t, t.addEventListener("load", function() {
      return l.loading |= 1;
    }), t.addEventListener("error", function() {
      return l.loading |= 2;
    });
  }
  function xo(e) {
    return '[src="' + tn(e) + '"]';
  }
  function Nr(e) {
    return "script[async]" + e;
  }
  function Bg(e, t, n) {
    if (t.count++, t.instance === null)
      switch (t.type) {
        case "style":
          var l = e.querySelector(
            'style[data-href~="' + tn(n.href) + '"]'
          );
          if (l)
            return t.instance = l, mt(l), l;
          var r = B({}, n, {
            "data-href": n.href,
            "data-precedence": n.precedence,
            href: null,
            precedence: null
          });
          return l = (e.ownerDocument || e).createElement(
            "style"
          ), mt(l), xt(l, "style", r), Sc(l, n.precedence, e), t.instance = l;
        case "stylesheet":
          r = Co(n.href);
          var u = e.querySelector(
            Ar(r)
          );
          if (u)
            return t.state.loading |= 4, t.instance = u, mt(u), u;
          l = Hg(n), (r = sn.get(r)) && Kf(l, r), u = (e.ownerDocument || e).createElement("link"), mt(u);
          var p = u;
          return p._p = new Promise(function(S, O) {
            p.onload = S, p.onerror = O;
          }), xt(u, "link", l), t.state.loading |= 4, Sc(u, n.precedence, e), t.instance = u;
        case "script":
          return u = xo(n.src), (r = e.querySelector(
            Nr(u)
          )) ? (t.instance = r, mt(r), r) : (l = n, (r = sn.get(u)) && (l = B({}, n), Qf(l, r)), e = e.ownerDocument || e, r = e.createElement("script"), mt(r), xt(r, "link", l), e.head.appendChild(r), t.instance = r);
        case "void":
          return null;
        default:
          throw Error(c(443, t.type));
      }
    else
      t.type === "stylesheet" && (t.state.loading & 4) === 0 && (l = t.instance, t.state.loading |= 4, Sc(l, n.precedence, e));
    return t.instance;
  }
  function Sc(e, t, n) {
    for (var l = n.querySelectorAll(
      'link[rel="stylesheet"][data-precedence],style[data-precedence]'
    ), r = l.length ? l[l.length - 1] : null, u = r, p = 0; p < l.length; p++) {
      var S = l[p];
      if (S.dataset.precedence === t) u = S;
      else if (u !== r) break;
    }
    u ? u.parentNode.insertBefore(e, u.nextSibling) : (t = n.nodeType === 9 ? n.head : n, t.insertBefore(e, t.firstChild));
  }
  function Kf(e, t) {
    e.crossOrigin == null && (e.crossOrigin = t.crossOrigin), e.referrerPolicy == null && (e.referrerPolicy = t.referrerPolicy), e.title == null && (e.title = t.title);
  }
  function Qf(e, t) {
    e.crossOrigin == null && (e.crossOrigin = t.crossOrigin), e.referrerPolicy == null && (e.referrerPolicy = t.referrerPolicy), e.integrity == null && (e.integrity = t.integrity);
  }
  var Ec = null;
  function kg(e, t, n) {
    if (Ec === null) {
      var l = /* @__PURE__ */ new Map(), r = Ec = /* @__PURE__ */ new Map();
      r.set(n, l);
    } else
      r = Ec, l = r.get(n), l || (l = /* @__PURE__ */ new Map(), r.set(n, l));
    if (l.has(e)) return l;
    for (l.set(e, null), n = n.getElementsByTagName(e), r = 0; r < n.length; r++) {
      var u = n[r];
      if (!(u[qo] || u[yt] || e === "link" && u.getAttribute("rel") === "stylesheet") && u.namespaceURI !== "http://www.w3.org/2000/svg") {
        var p = u.getAttribute(t) || "";
        p = e + p;
        var S = l.get(p);
        S ? S.push(u) : l.set(p, [u]);
      }
    }
    return l;
  }
  function Zf(e, t, n) {
    e = e.ownerDocument || e, e.head.insertBefore(
      n,
      t === "title" ? e.querySelector("head > title") : null
    );
  }
  function _x(e, t, n) {
    if (n === 1 || t.itemProp != null) return !1;
    switch (e) {
      case "meta":
      case "title":
        return !0;
      case "style":
        if (typeof t.precedence != "string" || typeof t.href != "string" || t.href === "")
          break;
        return !0;
      case "link":
        if (typeof t.rel != "string" || typeof t.href != "string" || t.href === "" || t.onLoad || t.onError)
          break;
        return t.rel === "stylesheet" ? (e = t.disabled, typeof t.precedence == "string" && e == null) : !0;
      case "script":
        if (t.async && typeof t.async != "function" && typeof t.async != "symbol" && !t.onLoad && !t.onError && t.src && typeof t.src == "string")
          return !0;
    }
    return !1;
  }
  function Pg(e, t) {
    return e === "img" && t.src != null && t.src !== "" && t.onLoad == null && t.loading !== "lazy";
  }
  function Gg(e) {
    return !(e.type === "stylesheet" && (e.state.loading & 3) === 0);
  }
  function Ig(e) {
    return (e.width || 100) * (e.height || 100) * (typeof devicePixelRatio == "number" ? devicePixelRatio : 1) * 0.25;
  }
  function Vg(e, t) {
    typeof t.decode == "function" && (e.imgCount++, t.complete || (e.imgBytes += Ig(t), e.suspenseyImages.push(t)), e = Ax.bind(e), t.decode().then(e, e));
  }
  function Ox(e, t, n, l) {
    if (n.type === "stylesheet" && (typeof l.media != "string" || matchMedia(l.media).matches !== !1) && (n.state.loading & 4) === 0) {
      if (n.instance === null) {
        var r = Co(l.href), u = t.querySelector(
          Ar(r)
        );
        if (u) {
          t = u._p, t !== null && typeof t == "object" && typeof t.then == "function" && (e.count++, e = Mr.bind(e), t.then(e, e)), n.state.loading |= 4, n.instance = u, mt(u);
          return;
        }
        u = t.ownerDocument || t, l = Hg(l), (r = sn.get(r)) && Kf(l, r), u = u.createElement("link"), mt(u);
        var p = u;
        p._p = new Promise(function(S, O) {
          p.onload = S, p.onerror = O;
        }), xt(u, "link", l), n.instance = u;
      }
      e.stylesheets === null && (e.stylesheets = /* @__PURE__ */ new Map()), e.stylesheets.set(n, t), (t = n.state.preload) && (n.state.loading & 3) === 0 && (e.count++, n = Mr.bind(e), t.addEventListener("load", n), t.addEventListener("error", n));
    }
  }
  var Cc = 0;
  function Rx(e, t) {
    return e.stylesheets && e.count === 0 && wc(e, e.stylesheets), 0 < e.count || 0 < e.imgCount ? function(n) {
      var l = setTimeout(function() {
        if (e.stylesheets && wc(e, e.stylesheets), e.unsuspend) {
          var u = e.unsuspend;
          e.unsuspend = null, u();
        }
      }, 6e4 + t);
      0 < e.imgBytes && Cc === 0 && (Cc = 62500 * X1());
      var r = setTimeout(
        function() {
          if (e.waitingForImages = !1, e.count === 0 && (e.stylesheets && wc(e, e.stylesheets), e.unsuspend)) {
            var u = e.unsuspend;
            e.unsuspend = null, u();
          }
        },
        (e.imgBytes > Cc ? 50 : 800) + t
      );
      return e.unsuspend = n, function() {
        e.unsuspend = null, clearTimeout(l), clearTimeout(r);
      };
    } : null;
  }
  function Yg(e) {
    if (e.count === 0 && (e.imgCount === 0 || !e.waitingForImages)) {
      if (e.stylesheets) wc(e, e.stylesheets);
      else if (e.unsuspend) {
        var t = e.unsuspend;
        e.unsuspend = null, t();
      }
    }
  }
  function Mr() {
    this.count--, Yg(this);
  }
  function Ax() {
    this.imgCount--, Yg(this);
  }
  var xc = null;
  function wc(e, t) {
    e.stylesheets = null, e.unsuspend !== null && (e.count++, xc = /* @__PURE__ */ new Map(), t.forEach(Nx, e), xc = null, Mr.call(e));
  }
  function Nx(e, t) {
    if (!(t.state.loading & 4)) {
      var n = xc.get(e);
      if (n) var l = n.get(null);
      else {
        n = /* @__PURE__ */ new Map(), xc.set(e, n);
        for (var r = e.querySelectorAll(
          "link[data-precedence],style[data-precedence]"
        ), u = 0; u < r.length; u++) {
          var p = r[u];
          (p.nodeName === "LINK" || p.getAttribute("media") !== "not all") && (n.set(p.dataset.precedence, p), l = p);
        }
        l && n.set(null, l);
      }
      r = t.instance, p = r.getAttribute("data-precedence"), u = n.get(p) || l, u === l && n.set(null, r), n.set(p, r), this.count++, l = Mr.bind(this), r.addEventListener("load", l), r.addEventListener("error", l), u ? u.parentNode.insertBefore(r, u.nextSibling) : (e = e.nodeType === 9 ? e.head : e, e.insertBefore(r, e.firstChild)), t.state.loading |= 4;
    }
  }
  var wo = {
    $$typeof: ae,
    Provider: null,
    Consumer: null,
    _currentValue: ye,
    _currentValue2: ye,
    _threadCount: 0
  };
  function Mx(e, t, n, l, r, u, p, S, O) {
    this.tag = 1, this.containerInfo = e, this.pingCache = this.current = this.pendingChildren = null, this.timeoutHandle = -1, this.callbackNode = this.next = this.pendingContext = this.context = this.cancelPendingCommit = null, this.callbackPriority = 0, this.expirationTimes = Ru(-1), this.entangledLanes = this.shellSuspendCounter = this.errorRecoveryDisabledLanes = this.expiredLanes = this.warmLanes = this.pingedLanes = this.suspendedLanes = this.pendingLanes = 0, this.entanglements = Ru(0), this.hiddenUpdates = Ru(null), this.identifierPrefix = l, this.onUncaughtError = r, this.onCaughtError = u, this.onRecoverableError = p, this.pooledCache = null, this.pooledCacheLanes = 0, this.formState = O, this.transitionTypes = null, this.incompleteTransitions = /* @__PURE__ */ new Map();
  }
  function qg(e, t, n, l, r, u, p, S, O, k, V, Q) {
    return e = new Mx(
      e,
      t,
      n,
      p,
      O,
      k,
      V,
      Q,
      S
    ), t = 1, u === !0 && (t |= 24), u = jt(3, null, null, t), e.current = u, u.stateNode = e, t = us(), t.refCount++, e.pooledCache = t, t.refCount++, u.memoizedState = {
      element: l,
      isDehydrated: n,
      cache: t
    }, ms(u), e;
  }
  function Xg(e) {
    return e ? (e = Za, e) : Za;
  }
  function Kg(e, t, n, l, r, u) {
    r = Xg(r), l.context === null ? l.context = r : l.pendingContext = r, l = Cl(t), l.payload = { element: n }, u = u === void 0 ? null : u, u !== null && (l.callback = u), n = xl(e, l, t), n !== null && (kt(n, e, t), cr(n, e, t));
  }
  function Qg(e, t) {
    if (e = e.memoizedState, e !== null && e.dehydrated !== null) {
      var n = e.retryLane;
      e.retryLane = n !== 0 && n < t ? n : t;
    }
  }
  function Ff(e, t) {
    Qg(e, t), (e = e.alternate) && Qg(e, t);
  }
  function Zg(e) {
    if (e.tag === 13 || e.tag === 31) {
      var t = ia(e, 67108864);
      t !== null && kt(t, e, 67108864), Ff(e, 67108864);
    }
  }
  function Fg(e) {
    if (e.tag === 13 || e.tag === 31) {
      var t = $t();
      t = Au(t);
      var n = ia(e, t);
      n !== null && kt(n, e, t), Ff(e, t);
    }
  }
  var To = !0;
  function Dx(e, t, n, l) {
    var r = ie.T;
    ie.T = null;
    var u = se.p;
    try {
      se.p = 2, $f(e, t, n, l);
    } finally {
      se.p = u, ie.T = r;
    }
  }
  function zx(e, t, n, l) {
    var r = ie.T;
    ie.T = null;
    var u = se.p;
    try {
      se.p = 8, $f(e, t, n, l);
    } finally {
      se.p = u, ie.T = r;
    }
  }
  function $f(e, t, n, l) {
    if (To) {
      var r = Jf(l);
      if (r === null)
        Df(
          e,
          t,
          l,
          Tc,
          n
        ), Jg(e, l);
      else if (jx(
        r,
        e,
        t,
        n,
        l
      ))
        l.stopPropagation();
      else if (Jg(e, l), t & 4 && -1 < Ux.indexOf(e)) {
        for (; r !== null; ) {
          var u = Ba(r);
          if (u !== null)
            switch (u.tag) {
              case 3:
                if (u = u.stateNode, u.current.memoizedState.isDehydrated) {
                  var p = na(u.pendingLanes);
                  if (p !== 0) {
                    var S = u;
                    for (S.pendingLanes |= 2, S.entangledLanes |= 2; p; ) {
                      var O = 1 << 31 - Yt(p);
                      S.entanglements[1] |= O, p &= ~O;
                    }
                    Dn(u), (He & 6) === 0 && (sc = It() + 500, wr(0));
                  }
                }
                break;
              case 31:
              case 13:
                S = ia(u, 2), S !== null && kt(S, u, 2), mc(), Ff(u, 2);
            }
          if (u = Jf(l), u === null && Df(
            e,
            t,
            l,
            Tc,
            n
          ), u === r) break;
          r = u;
        }
        r !== null && l.stopPropagation();
      } else
        Df(
          e,
          t,
          l,
          null,
          n
        );
    }
  }
  function Jf(e) {
    return e = Lu(e), Wf(e);
  }
  var Tc = null;
  function Wf(e) {
    if (Tc = null, e = la(e), e !== null) {
      var t = d(e);
      if (t === null) e = null;
      else {
        var n = t.tag;
        if (n === 13) {
          if (e = m(t), e !== null) return e;
          e = null;
        } else if (n === 31) {
          if (e = v(t), e !== null) return e;
          e = null;
        } else if (n === 3) {
          if (t.stateNode.current.memoizedState.isDehydrated)
            return t.tag === 3 ? t.stateNode.containerInfo : null;
          e = null;
        } else t !== e && (e = null);
      }
    }
    return Tc = e, null;
  }
  function $g(e) {
    switch (e) {
      case "beforetoggle":
      case "cancel":
      case "click":
      case "close":
      case "contextmenu":
      case "copy":
      case "cut":
      case "auxclick":
      case "dblclick":
      case "dragend":
      case "dragstart":
      case "drop":
      case "focusin":
      case "focusout":
      case "input":
      case "invalid":
      case "keydown":
      case "keypress":
      case "keyup":
      case "mousedown":
      case "mouseup":
      case "paste":
      case "pause":
      case "play":
      case "pointercancel":
      case "pointerdown":
      case "pointerup":
      case "ratechange":
      case "reset":
      case "seeked":
      case "submit":
      case "toggle":
      case "touchcancel":
      case "touchend":
      case "touchstart":
      case "volumechange":
      case "change":
      case "selectionchange":
      case "textInput":
      case "compositionstart":
      case "compositionend":
      case "compositionupdate":
      case "beforeblur":
      case "afterblur":
      case "beforeinput":
      case "blur":
      case "fullscreenchange":
      case "fullscreenerror":
      case "focus":
      case "hashchange":
      case "popstate":
      case "select":
      case "selectstart":
        return 2;
      case "drag":
      case "dragenter":
      case "dragexit":
      case "dragleave":
      case "dragover":
      case "mousemove":
      case "mouseout":
      case "mouseover":
      case "pointermove":
      case "pointerout":
      case "pointerover":
      case "resize":
      case "scroll":
      case "touchmove":
      case "wheel":
      case "mouseenter":
      case "mouseleave":
      case "pointerenter":
      case "pointerleave":
        return 8;
      case "message":
        switch (XE()) {
          case Lm:
            return 2;
          case Hm:
            return 8;
          case ai:
          case KE:
            return 32;
          case Bm:
            return 268435456;
          default:
            return 32;
        }
      default:
        return 32;
    }
  }
  var ed = !1, jl = null, Ll = null, Hl = null, Dr = /* @__PURE__ */ new Map(), zr = /* @__PURE__ */ new Map(), Bl = [], Ux = "mousedown mouseup touchcancel touchend touchstart auxclick dblclick pointercancel pointerdown pointerup dragend dragstart drop compositionend compositionstart keydown keypress keyup input textInput copy cut paste click change contextmenu reset".split(
    " "
  );
  function Jg(e, t) {
    switch (e) {
      case "focusin":
      case "focusout":
        jl = null;
        break;
      case "dragenter":
      case "dragleave":
        Ll = null;
        break;
      case "mouseover":
      case "mouseout":
        Hl = null;
        break;
      case "pointerover":
      case "pointerout":
        Dr.delete(t.pointerId);
        break;
      case "gotpointercapture":
      case "lostpointercapture":
        zr.delete(t.pointerId);
    }
  }
  function Ur(e, t, n, l, r, u) {
    return e === null || e.nativeEvent !== u ? (e = {
      blockedOn: t,
      domEventName: n,
      eventSystemFlags: l,
      nativeEvent: u,
      targetContainers: [r]
    }, t !== null && (t = Ba(t), t !== null && Zg(t)), e) : (e.eventSystemFlags |= l, t = e.targetContainers, r !== null && t.indexOf(r) === -1 && t.push(r), e);
  }
  function jx(e, t, n, l, r) {
    switch (t) {
      case "focusin":
        return jl = Ur(
          jl,
          e,
          t,
          n,
          l,
          r
        ), !0;
      case "dragenter":
        return Ll = Ur(
          Ll,
          e,
          t,
          n,
          l,
          r
        ), !0;
      case "mouseover":
        return Hl = Ur(
          Hl,
          e,
          t,
          n,
          l,
          r
        ), !0;
      case "pointerover":
        var u = r.pointerId;
        return Dr.set(
          u,
          Ur(
            Dr.get(u) || null,
            e,
            t,
            n,
            l,
            r
          )
        ), !0;
      case "gotpointercapture":
        return u = r.pointerId, zr.set(
          u,
          Ur(
            zr.get(u) || null,
            e,
            t,
            n,
            l,
            r
          )
        ), !0;
    }
    return !1;
  }
  function Wg(e) {
    var t = la(e.target);
    if (t !== null) {
      var n = d(t);
      if (n !== null) {
        if (t = n.tag, t === 13) {
          if (t = m(n), t !== null) {
            e.blockedOn = t, qm(e.priority, function() {
              Fg(n);
            });
            return;
          }
        } else if (t === 31) {
          if (t = v(n), t !== null) {
            e.blockedOn = t, qm(e.priority, function() {
              Fg(n);
            });
            return;
          }
        } else if (t === 3 && n.stateNode.current.memoizedState.isDehydrated) {
          e.blockedOn = n.tag === 3 ? n.stateNode.containerInfo : null;
          return;
        }
      }
    }
    e.blockedOn = null;
  }
  function _c(e) {
    if (e.blockedOn !== null) return !1;
    for (var t = e.targetContainers; 0 < t.length; ) {
      var n = Jf(e.nativeEvent);
      if (n === null) {
        n = e.nativeEvent;
        var l = new n.constructor(
          n.type,
          n
        );
        ju = l, n.target.dispatchEvent(l), ju = null;
      } else
        return t = Ba(n), t !== null && Zg(t), e.blockedOn = n, !1;
      t.shift();
    }
    return !0;
  }
  function ey(e, t, n) {
    _c(e) && n.delete(t);
  }
  function Lx() {
    ed = !1, jl !== null && _c(jl) && (jl = null), Ll !== null && _c(Ll) && (Ll = null), Hl !== null && _c(Hl) && (Hl = null), Dr.forEach(ey), zr.forEach(ey);
  }
  function Oc(e, t) {
    e.blockedOn === t && (e.blockedOn = null, ed || (ed = !0, a.unstable_scheduleCallback(
      a.unstable_NormalPriority,
      Lx
    )));
  }
  var Rc = null;
  function ty(e) {
    Rc !== e && (Rc = e, a.unstable_scheduleCallback(
      a.unstable_NormalPriority,
      function() {
        Rc === e && (Rc = null);
        for (var t = 0; t < e.length; t += 3) {
          var n = e[t], l = e[t + 1], r = e[t + 2];
          if (typeof l != "function") {
            if (Wf(l || n) === null)
              continue;
            break;
          }
          var u = Ba(n);
          u !== null && (e.splice(t, 3), t -= 3, Us(
            u,
            {
              pending: !0,
              data: r,
              method: n.method,
              action: l
            },
            l,
            r
          ));
        }
      }
    ));
  }
  function _o(e) {
    function t(O) {
      return Oc(O, e);
    }
    jl !== null && Oc(jl, e), Ll !== null && Oc(Ll, e), Hl !== null && Oc(Hl, e), Dr.forEach(t), zr.forEach(t);
    for (var n = 0; n < Bl.length; n++) {
      var l = Bl[n];
      l.blockedOn === e && (l.blockedOn = null);
    }
    for (; 0 < Bl.length && (n = Bl[0], n.blockedOn === null); )
      Wg(n), n.blockedOn === null && Bl.shift();
    if (n = (e.ownerDocument || e).$$reactFormReplay, n != null)
      for (l = 0; l < n.length; l += 3) {
        var r = n[l], u = n[l + 1], p = r[Ut] || null;
        if (typeof u == "function")
          p || ty(n);
        else if (p) {
          var S = null;
          if (u && u.hasAttribute("formAction")) {
            if (r = u, p = u[Ut] || null)
              S = p.formAction;
            else if (Wf(r) !== null) continue;
          } else S = p.action;
          typeof S == "function" ? n[l + 1] = S : (n.splice(l, 3), l -= 3), ty(n);
        }
      }
  }
  function ny() {
    function e(u) {
      u.canIntercept && u.info === "react-transition" && u.intercept({
        handler: function() {
          return new Promise(function(p) {
            return r = p;
          });
        },
        focusReset: "manual",
        scroll: "manual"
      });
    }
    function t() {
      r !== null && (r(), r = null), l || setTimeout(n, 20);
    }
    function n() {
      if (!l && !navigation.transition) {
        var u = navigation.currentEntry;
        u && u.url != null && navigation.navigate(u.url, {
          state: u.getState(),
          info: "react-transition",
          history: "replace"
        });
      }
    }
    if (typeof navigation == "object") {
      var l = !1, r = null;
      return navigation.addEventListener("navigate", e), navigation.addEventListener("navigatesuccess", t), navigation.addEventListener("navigateerror", t), setTimeout(n, 100), function() {
        l = !0, navigation.removeEventListener("navigate", e), navigation.removeEventListener("navigatesuccess", t), navigation.removeEventListener("navigateerror", t), r !== null && (r(), r = null);
      };
    }
  }
  function td(e) {
    this._internalRoot = e;
  }
  Ac.prototype.render = td.prototype.render = function(e) {
    var t = this._internalRoot;
    if (t === null) throw Error(c(409));
    var n = t.current, l = $t();
    Kg(n, l, e, t, null, null);
  }, Ac.prototype.unmount = td.prototype.unmount = function() {
    var e = this._internalRoot;
    if (e !== null) {
      this._internalRoot = null;
      var t = e.containerInfo;
      Kg(e.current, 2, null, e, null, null), mc(), t[Ha] = null;
    }
  };
  function Ac(e) {
    this._internalRoot = e;
  }
  Ac.prototype.unstable_scheduleHydration = function(e) {
    if (e) {
      var t = Ym();
      e = { blockedOn: null, target: e, priority: t };
      for (var n = 0; n < Bl.length && t !== 0 && t < Bl[n].priority; n++) ;
      Bl.splice(n, 0, e), n === 0 && Wg(e);
    }
  };
  var ly = o.version;
  if (ly !== "19.3.1")
    throw Error(
      c(
        527,
        ly,
        "19.3.1"
      )
    );
  se.findDOMNode = function(e) {
    var t = e._reactInternals;
    if (t === void 0)
      throw typeof e.render == "function" ? Error(c(188)) : (e = Object.keys(e).join(","), Error(c(268, e)));
    return e = g(t), e = e !== null ? b(e) : null, e = e === null ? null : e.stateNode, e;
  };
  var Hx = {
    bundleType: 0,
    version: "19.3.1",
    rendererPackageName: "react-dom",
    currentDispatcherRef: ie,
    reconcilerVersion: "19.3.1"
  };
  if (typeof __REACT_DEVTOOLS_GLOBAL_HOOK__ < "u") {
    var Nc = __REACT_DEVTOOLS_GLOBAL_HOOK__;
    if (!Nc.isDisabled && Nc.supportsFiber)
      try {
        Io = Nc.inject(
          Hx
        ), Vt = Nc;
      } catch {
      }
  }
  return jr.createRoot = function(e, t) {
    if (!s(e)) throw Error(c(299));
    var n = !1, l = "", r = Xp, u = Kp, p = Qp;
    return t != null && (t.unstable_strictMode === !0 && (n = !0), t.identifierPrefix !== void 0 && (l = t.identifierPrefix), t.onUncaughtError !== void 0 && (r = t.onUncaughtError), t.onCaughtError !== void 0 && (u = t.onCaughtError), t.onRecoverableError !== void 0 && (p = t.onRecoverableError)), t = qg(
      e,
      1,
      !1,
      null,
      null,
      n,
      l,
      null,
      r,
      u,
      p,
      ny
    ), e[Ha] = t.current, Mf(e), new td(t);
  }, jr.hydrateRoot = function(e, t, n) {
    if (!s(e)) throw Error(c(299));
    var l = !1, r = "", u = Xp, p = Kp, S = Qp, O = null;
    return n != null && (n.unstable_strictMode === !0 && (l = !0), n.identifierPrefix !== void 0 && (r = n.identifierPrefix), n.onUncaughtError !== void 0 && (u = n.onUncaughtError), n.onCaughtError !== void 0 && (p = n.onCaughtError), n.onRecoverableError !== void 0 && (S = n.onRecoverableError), n.formState !== void 0 && (O = n.formState)), t = qg(
      e,
      1,
      !0,
      t,
      n ?? null,
      l,
      r,
      O,
      u,
      p,
      S,
      ny
    ), t.context = Xg(null), n = t.current, l = $t(), l = Au(l), r = Cl(l), r.callback = null, xl(n, r, l), n = l, t.current.lanes = n, Yo(t, n), Dn(t), e[Ha] = t.current, Mf(e), new Ac(t);
  }, jr.version = "19.3.1", jr;
}
var fy;
function qx() {
  if (fy) return ld.exports;
  fy = 1;
  function a() {
    if (!(typeof __REACT_DEVTOOLS_GLOBAL_HOOK__ > "u" || typeof __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE != "function"))
      try {
        __REACT_DEVTOOLS_GLOBAL_HOOK__.checkDCE(a);
      } catch (o) {
        console.error(o);
      }
  }
  return a(), ld.exports = Yx(), ld.exports;
}
var Xx = qx();
class Br extends Error {
  constructor(o) {
    let i = o;
    if (typeof i == "string")
      try {
        i = JSON.parse(i);
      } catch {
      }
    const c = i && typeof i == "object" ? i : null;
    super(c?.message || String(o)), this.name = "ServiceError", this.code = c?.code || "SERVICE_ERROR", this.details = c?.details ?? null;
  }
  toJSON() {
    return { code: this.code, message: this.message, details: this.details };
  }
}
function Kx() {
  let a = 0, o, i, c, s;
  const d = /* @__PURE__ */ new Map(), m = /* @__PURE__ */ new Map(), v = new Promise((x, T) => {
    c = x, s = T;
  }), y = (x = "Plugin page disconnected") => {
    if (!i) {
      i = new Error(x), clearTimeout(h), window.removeEventListener("message", b), window.removeEventListener("pagehide", g), window.removeEventListener("load", E), s(i);
      for (const T of d.values())
        clearTimeout(T.timer), T.reject(i);
      d.clear(), m.clear(), o?.close();
    }
  }, g = () => y(), b = (x) => {
    i || x.source !== window.parent || x.data?.type !== "renpylens:connected" || !x.ports[0] || (window.removeEventListener("message", b), clearTimeout(h), o = x.ports[0], o.onmessage = async ({ data: T }) => {
      if (i) return;
      if (T.kind === "disconnect") {
        y(T.error);
        return;
      }
      if (T.kind === "event") {
        const C = [...m.get(T.name) ?? []];
        try {
          const _ = await Promise.all(C.map((A) => A({ payload: T.payload })));
          !i && T.id && o.postMessage({ kind: "response", id: T.id, result: _.every((A) => A !== !1) });
        } catch {
          !i && T.id && o.postMessage({ kind: "response", id: T.id, result: !1 });
        }
        return;
      }
      const w = d.get(T.id);
      w && (d.delete(T.id), clearTimeout(w.timer), T.error ? w.reject(new Br(T.error)) : w.resolve(T.result));
    }, o.onmessageerror = () => y("Invalid plugin page message"), o.start(), c());
  }, h = setTimeout(() => y("Plugin page connection timed out"), 15e3);
  window.addEventListener("message", b), window.addEventListener("pagehide", g);
  const E = () => window.parent.postMessage({ type: "renpylens:connect" }, "*");
  return document.readyState === "complete" ? E() : window.addEventListener("load", E, { once: !0 }), v.catch(() => {
  }), {
    dispose: y,
    async invoke(x, T = {}) {
      if (await v, i) throw i;
      return new Promise((w, C) => {
        const _ = ++a, A = setTimeout(() => {
          d.delete(_), C(new Error("Plugin page request timed out"));
        }, 12e4);
        d.set(_, { resolve: w, reject: C, timer: A }), o.postMessage({ kind: "request", id: _, method: x, params: T });
      });
    },
    async listen(x, T) {
      if (await v, i) throw i;
      return m.has(x) || m.set(x, /* @__PURE__ */ new Set()), m.get(x).add(T), () => m.get(x)?.delete(T);
    }
  };
}
const Kc = typeof window < "u" && window.parent !== window ? Kx() : null, Qx = (a, o = {}) => Kc ? Kc.invoke(a, o) : window.__TAURI__?.core ? window.__TAURI__.core.invoke("plugin_call", { method: a, params: o }) : Promise.reject(new Error("Open this panel in RenpyLens"));
function Zx(a, o) {
  const i = a;
  a = async (s, d) => {
    try {
      return await i(s, d);
    } catch (m) {
      throw m instanceof Br ? m : new Br(m);
    }
  };
  async function c(s, d, m, { provider: v, signal: y, onProgress: g } = {}) {
    const b = () => new Br({ code: "CANCELLED", message: "Service request cancelled", details: null });
    if (y?.aborted) throw b();
    const { request_id: h } = await a("services.open", {});
    let E, x, T;
    const w = new Promise((A, R) => {
      T = R;
    }), C = (A = b()) => {
      T(A), a("services.cancel", { request_id: h }).catch(() => {
      });
    }, _ = () => C();
    try {
      if (E = await o("plugin-service-progress", ({ payload: A }) => {
        if (A.request_id === h)
          try {
            g?.(A.value);
          } catch (R) {
            C(R);
          }
      }), y?.addEventListener("abort", _, { once: !0 }), y?.aborted) throw b();
      return x = setTimeout(() => C(new Br({ code: "TIMEOUT", message: "Service request timed out", details: null })), 12e4), await Promise.race([a("services.call", { service: s, method: d, params: m, provider: v, request_id: h }), w]);
    } finally {
      clearTimeout(x), E?.(), y?.removeEventListener("abort", _), a("services.cancel", { request_id: h }).catch(() => {
      });
    }
  }
  return {
    onClose: (s) => o("plugin-close-requested", s),
    onPrepare: (s) => o("plugin-save-requested", async ({ payload: d }) => {
      let m = !1;
      try {
        m = await s() !== !1;
      } finally {
        await a("ui.save_result", { request_id: d.request_id, saved: m });
      }
    }),
    guardClose: (s) => a("ui.guard_close", { enabled: s }),
    close: () => a("ui.close"),
    context: () => a("context.get"),
    describe: () => a("ui.describe"),
    settings: {
      get: () => a("settings.get"),
      patch: (s, d = {}) => a("settings.patch", { fields: s, options: d })
    },
    tasks: {
      results: (s, d = 0, m = 200) => a("tasks.results", { task_id: s, offset: d, limit: m }),
      get: () => a("tasks.get"),
      cancel: (s) => a("tasks.cancel", { task_id: s })
    },
    texts: {
      query: (s) => a("texts.query", s),
      locate: (s) => a("texts.locate", { id: s })
    },
    commands: {
      run: (s, d = {}) => a("tasks.start", { command_id: s, inputs: d })
    },
    changes: {
      preview: (s) => a("changes.preview", { results: s }),
      commit: (s, d, m = "fill_missing") => a("changes.commit", { preview_id: s, ids: d, mode: m })
    },
    services: {
      require: (s) => ({ call: (d, m, v) => c(s, d, m, v) })
    },
    events: {
      async subscribe(s, d) {
        return await a("events.subscribe", { name: s }), o("plugin-service-event", ({ payload: m }) => {
          m.name === s && d(m.payload);
        });
      }
    },
    async subscribe(s) {
      return o("plugin-event", (d) => s(d.payload));
    },
    async followTheme(s = () => {
    }) {
      const d = (b) => {
        const h = matchMedia("(prefers-color-scheme: dark)");
        document.documentElement.dataset.theme = b.theme === "system" ? h.matches ? "dark" : "light" : b.theme, document.documentElement.lang = b.locale.replace("_", "-"), s(b);
      };
      let m = await a("context.get");
      d(m);
      const v = matchMedia("(prefers-color-scheme: dark)"), y = () => d(m);
      v.addEventListener("change", y);
      const g = await o("plugin-context", (b) => {
        m = { ...m, ...b.payload }, d(m);
      });
      return () => {
        g(), v.removeEventListener("change", y);
      };
    }
  };
}
const Fx = Zx(
  Qx,
  (a, o) => Kc ? Kc.listen(a, o) : window.__TAURI__.event.listen(a, o)
);
function fb(a) {
  var o, i, c = "";
  if (typeof a == "string" || typeof a == "number") c += a;
  else if (typeof a == "object") if (Array.isArray(a)) {
    var s = a.length;
    for (o = 0; o < s; o++) a[o] && (i = fb(a[o])) && (c && (c += " "), c += i);
  } else for (i in a) a[i] && (c && (c += " "), c += i);
  return c;
}
function db() {
  for (var a, o, i = 0, c = "", s = arguments.length; i < s; i++) (a = arguments[i]) && (o = fb(a)) && (c && (c += " "), c += o);
  return c;
}
const dy = (a) => typeof a == "boolean" ? `${a}` : a === 0 ? "0" : a, my = db, $x = (a, o) => (i) => {
  var c;
  if (o?.variants == null) return my(a, i?.class, i?.className);
  const { variants: s, defaultVariants: d } = o, m = Object.keys(s).map((g) => {
    const b = i?.[g], h = d?.[g];
    if (b === null) return null;
    const E = dy(b) || dy(h);
    return s[g][E];
  }), v = i && Object.entries(i).reduce((g, b) => {
    let [h, E] = b;
    return E === void 0 || (g[h] = E), g;
  }, {}), y = o == null || (c = o.compoundVariants) === null || c === void 0 ? void 0 : c.reduce((g, b) => {
    let { class: h, className: E, ...x } = b;
    return Object.entries(x).every((T) => {
      let [w, C] = T;
      return Array.isArray(C) ? C.includes({
        ...d,
        ...v
      }[w]) : {
        ...d,
        ...v
      }[w] === C;
    }) ? [
      ...g,
      h,
      E
    ] : g;
  }, []);
  return my(a, m, y, i?.class, i?.className);
}, Jx = (a, o) => {
  const i = new Array(a.length + o.length);
  for (let c = 0; c < a.length; c++)
    i[c] = a[c];
  for (let c = 0; c < o.length; c++)
    i[a.length + c] = o[c];
  return i;
}, Wx = (a, o) => ({
  classGroupId: a,
  validator: o
}), mb = (a = /* @__PURE__ */ new Map(), o = null, i) => ({
  nextPart: a,
  validators: o,
  classGroupId: i
}), Qc = "-", vy = [], ew = "arbitrary..", tw = (a) => {
  const o = lw(a), {
    conflictingClassGroups: i,
    conflictingClassGroupModifiers: c
  } = a;
  return {
    getClassGroupId: (m) => {
      if (m.startsWith("[") && m.endsWith("]"))
        return nw(m);
      const v = m.split(Qc), y = v[0] === "" && v.length > 1 ? 1 : 0;
      return vb(v, y, o);
    },
    getConflictingClassGroupIds: (m, v) => {
      if (v) {
        const y = c[m], g = i[m];
        return y ? g ? Jx(g, y) : y : g || vy;
      }
      return i[m] || vy;
    }
  };
}, vb = (a, o, i) => {
  if (a.length - o === 0)
    return i.classGroupId;
  const s = a[o], d = i.nextPart.get(s);
  if (d) {
    const g = vb(a, o + 1, d);
    if (g) return g;
  }
  const m = i.validators;
  if (m === null)
    return;
  const v = o === 0 ? a.join(Qc) : a.slice(o).join(Qc), y = m.length;
  for (let g = 0; g < y; g++) {
    const b = m[g];
    if (b.validator(v))
      return b.classGroupId;
  }
}, nw = (a) => a.slice(1, -1).indexOf(":") === -1 ? void 0 : (() => {
  const o = a.slice(1, -1), i = o.indexOf(":"), c = o.slice(0, i);
  return c ? ew + c : void 0;
})(), lw = (a) => {
  const {
    theme: o,
    classGroups: i
  } = a;
  return aw(i, o);
}, aw = (a, o) => {
  const i = mb();
  for (const c in a) {
    const s = a[c];
    Xd(s, i, c, o);
  }
  return i;
}, Xd = (a, o, i, c) => {
  const s = a.length;
  for (let d = 0; d < s; d++) {
    const m = a[d];
    ow(m, o, i, c);
  }
}, ow = (a, o, i, c) => {
  if (typeof a == "string") {
    rw(a, o, i);
    return;
  }
  if (typeof a == "function") {
    iw(a, o, i, c);
    return;
  }
  cw(a, o, i, c);
}, rw = (a, o, i) => {
  const c = a === "" ? o : pb(o, a);
  c.classGroupId = i;
}, iw = (a, o, i, c) => {
  if (uw(a)) {
    Xd(a(c), o, i, c);
    return;
  }
  o.validators === null && (o.validators = []), o.validators.push(Wx(i, a));
}, cw = (a, o, i, c) => {
  const s = Object.entries(a), d = s.length;
  for (let m = 0; m < d; m++) {
    const [v, y] = s[m];
    Xd(y, pb(o, v), i, c);
  }
}, pb = (a, o) => {
  let i = a;
  const c = o.split(Qc), s = c.length;
  for (let d = 0; d < s; d++) {
    const m = c[d];
    let v = i.nextPart.get(m);
    v || (v = mb(), i.nextPart.set(m, v)), i = v;
  }
  return i;
}, uw = (a) => "isThemeGetter" in a && a.isThemeGetter === !0, sw = (a) => {
  if (a < 1)
    return {
      get: () => {
      },
      set: () => {
      }
    };
  let o = 0, i = /* @__PURE__ */ Object.create(null), c = /* @__PURE__ */ Object.create(null);
  const s = (d, m) => {
    i[d] = m, o++, o > a && (o = 0, c = i, i = /* @__PURE__ */ Object.create(null));
  };
  return {
    get(d) {
      let m = i[d];
      if (m !== void 0)
        return m;
      if ((m = c[d]) !== void 0)
        return s(d, m), m;
    },
    set(d, m) {
      d in i ? i[d] = m : s(d, m);
    }
  };
}, Cd = "!", py = ":", fw = [], hy = (a, o, i, c, s) => ({
  modifiers: a,
  hasImportantModifier: o,
  baseClassName: i,
  maybePostfixModifierPosition: c,
  isExternal: s
}), dw = (a) => {
  const {
    prefix: o,
    experimentalParseClassName: i
  } = a;
  let c = (s) => {
    const d = [];
    let m = 0, v = 0, y = 0, g;
    const b = s.length;
    for (let w = 0; w < b; w++) {
      const C = s[w];
      if (m === 0 && v === 0) {
        if (C === py) {
          d.push(s.slice(y, w)), y = w + 1;
          continue;
        }
        if (C === "/") {
          g = w;
          continue;
        }
      }
      C === "[" ? m++ : C === "]" ? m-- : C === "(" ? v++ : C === ")" && v--;
    }
    const h = d.length === 0 ? s : s.slice(y);
    let E = h, x = !1;
    h.endsWith(Cd) ? (E = h.slice(0, -1), x = !0) : (
      /**
       * In Tailwind CSS v3 the important modifier was at the start of the base class name. This is still supported for legacy reasons.
       * @see https://github.com/dcastil/tailwind-merge/issues/513#issuecomment-2614029864
       */
      h.startsWith(Cd) && (E = h.slice(1), x = !0)
    );
    const T = g && g > y ? g - y : void 0;
    return hy(d, x, E, T);
  };
  if (o) {
    const s = o + py, d = c;
    c = (m) => m.startsWith(s) ? d(m.slice(s.length)) : hy(fw, !1, m, void 0, !0);
  }
  if (i) {
    const s = c;
    c = (d) => i({
      className: d,
      parseClassName: s
    });
  }
  return c;
}, mw = (a) => {
  const o = /* @__PURE__ */ new Map();
  return a.orderSensitiveModifiers.forEach((i, c) => {
    o.set(i, 1e6 + c);
  }), (i) => {
    const c = [];
    let s = [];
    for (let d = 0; d < i.length; d++) {
      const m = i[d], v = m[0] === "[", y = o.has(m);
      v || y ? (s.length > 0 && (s.sort(), c.push(...s), s = []), c.push(m)) : s.push(m);
    }
    return s.length > 0 && (s.sort(), c.push(...s)), c;
  };
}, vw = (a) => ({
  cache: sw(a.cacheSize),
  parseClassName: dw(a),
  sortModifiers: mw(a),
  postfixLookupClassGroupIds: pw(a),
  ...tw(a)
}), pw = (a) => {
  const o = /* @__PURE__ */ Object.create(null), i = a.postfixLookupClassGroups;
  if (i)
    for (let c = 0; c < i.length; c++)
      o[i[c]] = !0;
  return o;
}, hw = /\s+/, gw = (a, o) => {
  const {
    parseClassName: i,
    getClassGroupId: c,
    getConflictingClassGroupIds: s,
    sortModifiers: d,
    postfixLookupClassGroupIds: m
  } = o, v = [], y = a.trim().split(hw);
  let g = "";
  for (let b = y.length - 1; b >= 0; b -= 1) {
    const h = y[b], {
      isExternal: E,
      modifiers: x,
      hasImportantModifier: T,
      baseClassName: w,
      maybePostfixModifierPosition: C
    } = i(h);
    if (E) {
      g = h + (g.length > 0 ? " " + g : g);
      continue;
    }
    let _ = !!C, A;
    if (_) {
      const B = w.substring(0, C);
      A = c(B);
      const z = A && m[A] ? c(w) : void 0;
      z && z !== A && (A = z, _ = !1);
    } else
      A = c(w);
    if (!A) {
      if (!_) {
        g = h + (g.length > 0 ? " " + g : g);
        continue;
      }
      if (A = c(w), !A) {
        g = h + (g.length > 0 ? " " + g : g);
        continue;
      }
      _ = !1;
    }
    const R = x.length === 0 ? "" : x.length === 1 ? x[0] : d(x).join(":"), N = T ? R + Cd : R, q = N + A;
    if (v.indexOf(q) > -1)
      continue;
    v.push(q);
    const P = s(A, _);
    for (let B = 0; B < P.length; ++B) {
      const z = P[B];
      v.push(N + z);
    }
    g = h + (g.length > 0 ? " " + g : g);
  }
  return g;
}, yw = (...a) => {
  let o = 0, i, c, s = "";
  for (; o < a.length; )
    (i = a[o++]) && (c = hb(i)) && (s && (s += " "), s += c);
  return s;
}, hb = (a) => {
  if (typeof a == "string")
    return a;
  let o, i = "";
  for (let c = 0; c < a.length; c++)
    a[c] && (o = hb(a[c])) && (i && (i += " "), i += o);
  return i;
}, bw = (a, ...o) => {
  let i, c, s, d;
  const m = (y) => {
    const g = o.reduce((b, h) => h(b), a());
    return i = vw(g), c = i.cache.get, s = i.cache.set, d = v, v(y);
  }, v = (y) => {
    const g = c(y);
    if (g)
      return g;
    const b = gw(y, i);
    return s(y, b), b;
  };
  return d = m, (...y) => d(yw(...y));
}, Sw = [], st = (a) => {
  const o = (i) => i[a] || Sw;
  return o.isThemeGetter = !0, o.themeKey = a, o;
}, gb = /^\[(?:(\w[\w-]*):)?(.+)\]$/i, yb = /^\((?:(\w[\w-]*):)?(.+)\)$/i, Ew = /^\d+(?:\.\d+)?\/\d+(?:\.\d+)?$/, Cw = /^(\d+(\.\d+)?)?(xs|sm|md|lg|xl)$/, xw = /\d+(%|px|r?em|[sdl]?v([hwib]|min|max)|pt|pc|in|cm|mm|cap|ch|ex|r?lh|cq(w|h|i|b|min|max))|\b(calc|min|max|clamp)\(.+\)|^0$/, ww = /^(rgba?|hsla?|hwb|(ok)?(lab|lch)|color-mix|color|light-dark)\(.+\)$/, Tw = /^(inset_)?-?((\d+)?\.?(\d+)[a-z]+|0)_-?((\d+)?\.?(\d+)[a-z]+|0)/, _w = /^(url|image|image-set|cross-fade|element|(repeating-)?(linear|radial|conic)-gradient)\(.+\)$/, Pl = (a) => Ew.test(a), _e = (a) => !!a && !Number.isNaN(Number(a)), zn = (a) => !!a && Number.isInteger(Number(a)), id = (a) => a.endsWith("%") && _e(a.slice(0, -1)), nl = (a) => Cw.test(a), bb = () => !0, Ow = (a) => (
  // `colorFunctionRegex` check is necessary because color functions can have percentages in them which which would be incorrectly classified as lengths.
  // For example, `hsl(0 0% 0%)` would be classified as a length without this check.
  // I could also use lookbehind assertion in `lengthUnitRegex` but that isn't supported widely enough.
  xw.test(a) && !ww.test(a)
), Kd = () => !1, Rw = (a) => Tw.test(a), Aw = (a) => _w.test(a), Nw = (a) => !de(a) && !me(a), Mw = (a) => a.startsWith("@container") && (a[10] === "/" && a[11] !== void 0 || a[11] === "s" && a[16] !== void 0 && a.startsWith("-size/", 10) || a[11] === "n" && a[18] !== void 0 && a.startsWith("-normal/", 10)), Dw = (a) => $l(a, Cb, Kd), de = (a) => gb.test(a), Ta = (a) => $l(a, xb, Ow), gy = (a) => $l(a, Pw, _e), zw = (a) => $l(a, Tb, bb), Uw = (a) => $l(a, wb, Kd), yy = (a) => $l(a, Sb, Kd), jw = (a) => $l(a, Eb, Aw), Mc = (a) => $l(a, _b, Rw), me = (a) => yb.test(a), Lr = (a) => Ma(a, xb), Lw = (a) => Ma(a, wb), by = (a) => Ma(a, Sb), Hw = (a) => Ma(a, Cb), Bw = (a) => Ma(a, Eb), Dc = (a) => Ma(a, _b, !0), kw = (a) => Ma(a, Tb, !0), $l = (a, o, i) => {
  const c = gb.exec(a);
  return c ? c[1] ? o(c[1]) : i(c[2]) : !1;
}, Ma = (a, o, i = !1) => {
  const c = yb.exec(a);
  return c ? c[1] ? o(c[1]) : i : !1;
}, Sb = (a) => a === "position" || a === "percentage", Eb = (a) => a === "image" || a === "url", Cb = (a) => a === "length" || a === "size" || a === "bg-size", xb = (a) => a === "length", Pw = (a) => a === "number", wb = (a) => a === "family-name", Tb = (a) => a === "number" || a === "weight", _b = (a) => a === "shadow", Gw = () => {
  const a = st("color"), o = st("font"), i = st("text"), c = st("font-weight"), s = st("tracking"), d = st("leading"), m = st("breakpoint"), v = st("container"), y = st("spacing"), g = st("radius"), b = st("shadow"), h = st("inset-shadow"), E = st("text-shadow"), x = st("drop-shadow"), T = st("blur"), w = st("perspective"), C = st("aspect"), _ = st("ease"), A = st("animate"), R = () => ["auto", "avoid", "all", "avoid-page", "page", "left", "right", "column"], N = () => [
    "center",
    "top",
    "bottom",
    "left",
    "right",
    "top-left",
    // Deprecated since Tailwind CSS v4.1.0, see https://github.com/tailwindlabs/tailwindcss/pull/17378
    "left-top",
    "top-right",
    // Deprecated since Tailwind CSS v4.1.0, see https://github.com/tailwindlabs/tailwindcss/pull/17378
    "right-top",
    "bottom-right",
    // Deprecated since Tailwind CSS v4.1.0, see https://github.com/tailwindlabs/tailwindcss/pull/17378
    "right-bottom",
    "bottom-left",
    // Deprecated since Tailwind CSS v4.1.0, see https://github.com/tailwindlabs/tailwindcss/pull/17378
    "left-bottom"
  ], q = () => [...N(), me, de], P = () => ["auto", "hidden", "clip", "visible", "scroll"], B = () => ["auto", "contain", "none"], z = () => [me, de, y], Z = () => [Pl, "full", "auto", ...z()], le = () => [zn, "none", "subgrid", me, de], J = () => ["auto", {
    span: ["full", zn, me, de]
  }, zn, me, de], W = () => [zn, "auto", me, de], oe = () => ["auto", "min", "max", "fr", me, de], re = () => ["start", "end", "center", "between", "around", "evenly", "stretch", "baseline", "center-safe", "end-safe"], ae = () => ["start", "end", "center", "stretch", "center-safe", "end-safe"], L = () => ["auto", ...z()], ee = () => [Pl, "auto", "full", "dvw", "dvh", "lvw", "lvh", "svw", "svh", "min", "max", "fit", ...z()], F = () => [v, Pl, "screen", "full", "dvw", "lvw", "svw", "min", "max", "fit", ...z()], $ = () => [Pl, "screen", "full", "lh", "dvh", "lvh", "svh", "min", "max", "fit", ...z()], Y = () => [a, me, de], ge = () => [...N(), by, yy, {
    position: [me, de]
  }], we = () => ["no-repeat", {
    repeat: ["", "x", "y", "space", "round"]
  }], je = () => ["auto", "cover", "contain", Hw, Dw, {
    size: [me, de]
  }], M = () => [id, Lr, Ta], X = () => [
    // Deprecated since Tailwind CSS v4.0.0
    "",
    "none",
    "full",
    g,
    me,
    de
  ], te = () => ["", _e, Lr, Ta], ne = () => ["solid", "dashed", "dotted", "double"], be = () => ["normal", "multiply", "screen", "overlay", "darken", "lighten", "color-dodge", "color-burn", "hard-light", "soft-light", "difference", "exclusion", "hue", "saturation", "color", "luminosity"], ve = () => [_e, id, by, yy], ce = () => [
    // Deprecated since Tailwind CSS v4.0.0
    "",
    "none",
    T,
    me,
    de
  ], ie = () => ["none", _e, me, de], se = () => ["none", _e, me, de], ye = () => [_e, me, de], Ae = () => [Pl, "full", ...z()];
  return {
    cacheSize: 500,
    theme: {
      animate: ["spin", "ping", "pulse", "bounce"],
      aspect: ["video"],
      blur: [nl],
      breakpoint: [nl],
      color: [bb],
      container: [nl],
      "drop-shadow": [nl],
      ease: ["in", "out", "in-out"],
      font: [Nw],
      "font-weight": ["thin", "extralight", "light", "normal", "medium", "semibold", "bold", "extrabold", "black"],
      "inset-shadow": [nl],
      leading: ["none", "tight", "snug", "normal", "relaxed", "loose"],
      perspective: ["dramatic", "near", "normal", "midrange", "distant", "none"],
      radius: [nl],
      shadow: [nl],
      spacing: ["px", _e],
      text: [nl],
      "text-shadow": [nl],
      tracking: ["tighter", "tight", "normal", "wide", "wider", "widest"]
    },
    classGroups: {
      // --------------
      // --- Layout ---
      // --------------
      /**
       * Aspect Ratio
       * @see https://tailwindcss.com/docs/aspect-ratio
       */
      aspect: [{
        aspect: ["auto", "square", Pl, de, me, C]
      }],
      /**
       * Container
       * @see https://tailwindcss.com/docs/container
       * @deprecated since Tailwind CSS v4.0.0
       */
      container: ["container"],
      /**
       * Container Type
       * @see https://tailwindcss.com/docs/responsive-design#container-queries
       */
      "container-type": [{
        "@container": ["", "normal", "size", me, de]
      }],
      /**
       * Container Name
       * @see https://tailwindcss.com/docs/responsive-design#named-containers
       */
      "container-named": [Mw],
      /**
       * Columns
       * @see https://tailwindcss.com/docs/columns
       */
      columns: [{
        columns: [_e, "auto", de, me, v]
      }],
      /**
       * Break After
       * @see https://tailwindcss.com/docs/break-after
       */
      "break-after": [{
        "break-after": R()
      }],
      /**
       * Break Before
       * @see https://tailwindcss.com/docs/break-before
       */
      "break-before": [{
        "break-before": R()
      }],
      /**
       * Break Inside
       * @see https://tailwindcss.com/docs/break-inside
       */
      "break-inside": [{
        "break-inside": ["auto", "avoid", "avoid-page", "avoid-column"]
      }],
      /**
       * Box Decoration Break
       * @see https://tailwindcss.com/docs/box-decoration-break
       */
      "box-decoration": [{
        "box-decoration": ["slice", "clone"]
      }],
      /**
       * Box Sizing
       * @see https://tailwindcss.com/docs/box-sizing
       */
      box: [{
        box: ["border", "content"]
      }],
      /**
       * Display
       * @see https://tailwindcss.com/docs/display
       */
      display: ["block", "inline-block", "inline", "flex", "inline-flex", "table", "inline-table", "table-caption", "table-cell", "table-column", "table-column-group", "table-footer-group", "table-header-group", "table-row-group", "table-row", "flow-root", "grid", "inline-grid", "contents", "list-item", "hidden"],
      /**
       * Screen Reader Only
       * @see https://tailwindcss.com/docs/display#screen-reader-only
       */
      sr: ["sr-only", "not-sr-only"],
      /**
       * Floats
       * @see https://tailwindcss.com/docs/float
       */
      float: [{
        float: ["right", "left", "none", "start", "end"]
      }],
      /**
       * Clear
       * @see https://tailwindcss.com/docs/clear
       */
      clear: [{
        clear: ["left", "right", "both", "none", "start", "end"]
      }],
      /**
       * Isolation
       * @see https://tailwindcss.com/docs/isolation
       */
      isolation: ["isolate", "isolation-auto"],
      /**
       * Object Fit
       * @see https://tailwindcss.com/docs/object-fit
       */
      "object-fit": [{
        object: ["contain", "cover", "fill", "none", "scale-down"]
      }],
      /**
       * Object Position
       * @see https://tailwindcss.com/docs/object-position
       */
      "object-position": [{
        object: q()
      }],
      /**
       * Overflow
       * @see https://tailwindcss.com/docs/overflow
       */
      overflow: [{
        overflow: P()
      }],
      /**
       * Overflow X
       * @see https://tailwindcss.com/docs/overflow
       */
      "overflow-x": [{
        "overflow-x": P()
      }],
      /**
       * Overflow Y
       * @see https://tailwindcss.com/docs/overflow
       */
      "overflow-y": [{
        "overflow-y": P()
      }],
      /**
       * Overscroll Behavior
       * @see https://tailwindcss.com/docs/overscroll-behavior
       */
      overscroll: [{
        overscroll: B()
      }],
      /**
       * Overscroll Behavior X
       * @see https://tailwindcss.com/docs/overscroll-behavior
       */
      "overscroll-x": [{
        "overscroll-x": B()
      }],
      /**
       * Overscroll Behavior Y
       * @see https://tailwindcss.com/docs/overscroll-behavior
       */
      "overscroll-y": [{
        "overscroll-y": B()
      }],
      /**
       * Position
       * @see https://tailwindcss.com/docs/position
       */
      position: ["static", "fixed", "absolute", "relative", "sticky"],
      /**
       * Inset
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      inset: [{
        inset: Z()
      }],
      /**
       * Inset Inline
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      "inset-x": [{
        "inset-x": Z()
      }],
      /**
       * Inset Block
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      "inset-y": [{
        "inset-y": Z()
      }],
      /**
       * Inset Inline Start
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       * @todo class group will be renamed to `inset-s` in next major release
       */
      start: [{
        "inset-s": Z(),
        /**
         * @deprecated since Tailwind CSS v4.2.0 in favor of `inset-s-*` utilities.
         * @see https://github.com/tailwindlabs/tailwindcss/pull/19613
         */
        start: Z()
      }],
      /**
       * Inset Inline End
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       * @todo class group will be renamed to `inset-e` in next major release
       */
      end: [{
        "inset-e": Z(),
        /**
         * @deprecated since Tailwind CSS v4.2.0 in favor of `inset-e-*` utilities.
         * @see https://github.com/tailwindlabs/tailwindcss/pull/19613
         */
        end: Z()
      }],
      /**
       * Inset Block Start
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      "inset-bs": [{
        "inset-bs": Z()
      }],
      /**
       * Inset Block End
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      "inset-be": [{
        "inset-be": Z()
      }],
      /**
       * Top
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      top: [{
        top: Z()
      }],
      /**
       * Right
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      right: [{
        right: Z()
      }],
      /**
       * Bottom
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      bottom: [{
        bottom: Z()
      }],
      /**
       * Left
       * @see https://tailwindcss.com/docs/top-right-bottom-left
       */
      left: [{
        left: Z()
      }],
      /**
       * Visibility
       * @see https://tailwindcss.com/docs/visibility
       */
      visibility: ["visible", "invisible", "collapse"],
      /**
       * Z-Index
       * @see https://tailwindcss.com/docs/z-index
       */
      z: [{
        z: [zn, "auto", me, de]
      }],
      // ------------------------
      // --- Flexbox and Grid ---
      // ------------------------
      /**
       * Flex Basis
       * @see https://tailwindcss.com/docs/flex-basis
       */
      basis: [{
        basis: [Pl, "full", "auto", v, ...z()]
      }],
      /**
       * Flex Direction
       * @see https://tailwindcss.com/docs/flex-direction
       */
      "flex-direction": [{
        flex: ["row", "row-reverse", "col", "col-reverse"]
      }],
      /**
       * Flex Wrap
       * @see https://tailwindcss.com/docs/flex-wrap
       */
      "flex-wrap": [{
        flex: ["nowrap", "wrap", "wrap-reverse"]
      }],
      /**
       * Flex
       * @see https://tailwindcss.com/docs/flex
       */
      flex: [{
        flex: [_e, Pl, "auto", "initial", "none", de]
      }],
      /**
       * Flex Grow
       * @see https://tailwindcss.com/docs/flex-grow
       */
      grow: [{
        grow: ["", _e, me, de]
      }],
      /**
       * Flex Shrink
       * @see https://tailwindcss.com/docs/flex-shrink
       */
      shrink: [{
        shrink: ["", _e, me, de]
      }],
      /**
       * Order
       * @see https://tailwindcss.com/docs/order
       */
      order: [{
        order: [zn, "first", "last", "none", me, de]
      }],
      /**
       * Grid Template Columns
       * @see https://tailwindcss.com/docs/grid-template-columns
       */
      "grid-cols": [{
        "grid-cols": le()
      }],
      /**
       * Grid Column Start / End
       * @see https://tailwindcss.com/docs/grid-column
       */
      "col-start-end": [{
        col: J()
      }],
      /**
       * Grid Column Start
       * @see https://tailwindcss.com/docs/grid-column
       */
      "col-start": [{
        "col-start": W()
      }],
      /**
       * Grid Column End
       * @see https://tailwindcss.com/docs/grid-column
       */
      "col-end": [{
        "col-end": W()
      }],
      /**
       * Grid Template Rows
       * @see https://tailwindcss.com/docs/grid-template-rows
       */
      "grid-rows": [{
        "grid-rows": le()
      }],
      /**
       * Grid Row Start / End
       * @see https://tailwindcss.com/docs/grid-row
       */
      "row-start-end": [{
        row: J()
      }],
      /**
       * Grid Row Start
       * @see https://tailwindcss.com/docs/grid-row
       */
      "row-start": [{
        "row-start": W()
      }],
      /**
       * Grid Row End
       * @see https://tailwindcss.com/docs/grid-row
       */
      "row-end": [{
        "row-end": W()
      }],
      /**
       * Grid Auto Flow
       * @see https://tailwindcss.com/docs/grid-auto-flow
       */
      "grid-flow": [{
        "grid-flow": ["row", "col", "dense", "row-dense", "col-dense"]
      }],
      /**
       * Grid Auto Columns
       * @see https://tailwindcss.com/docs/grid-auto-columns
       */
      "auto-cols": [{
        "auto-cols": oe()
      }],
      /**
       * Grid Auto Rows
       * @see https://tailwindcss.com/docs/grid-auto-rows
       */
      "auto-rows": [{
        "auto-rows": oe()
      }],
      /**
       * Gap
       * @see https://tailwindcss.com/docs/gap
       */
      gap: [{
        gap: z()
      }],
      /**
       * Gap X
       * @see https://tailwindcss.com/docs/gap
       */
      "gap-x": [{
        "gap-x": z()
      }],
      /**
       * Gap Y
       * @see https://tailwindcss.com/docs/gap
       */
      "gap-y": [{
        "gap-y": z()
      }],
      /**
       * Justify Content
       * @see https://tailwindcss.com/docs/justify-content
       */
      "justify-content": [{
        justify: [...re(), "normal"]
      }],
      /**
       * Justify Items
       * @see https://tailwindcss.com/docs/justify-items
       */
      "justify-items": [{
        "justify-items": [...ae(), "normal"]
      }],
      /**
       * Justify Self
       * @see https://tailwindcss.com/docs/justify-self
       */
      "justify-self": [{
        "justify-self": ["auto", ...ae()]
      }],
      /**
       * Align Content
       * @see https://tailwindcss.com/docs/align-content
       */
      "align-content": [{
        content: ["normal", ...re()]
      }],
      /**
       * Align Items
       * @see https://tailwindcss.com/docs/align-items
       */
      "align-items": [{
        items: [...ae(), {
          baseline: ["", "last"]
        }]
      }],
      /**
       * Align Self
       * @see https://tailwindcss.com/docs/align-self
       */
      "align-self": [{
        self: ["auto", ...ae(), {
          baseline: ["", "last"]
        }]
      }],
      /**
       * Place Content
       * @see https://tailwindcss.com/docs/place-content
       */
      "place-content": [{
        "place-content": re()
      }],
      /**
       * Place Items
       * @see https://tailwindcss.com/docs/place-items
       */
      "place-items": [{
        "place-items": [...ae(), "baseline"]
      }],
      /**
       * Place Self
       * @see https://tailwindcss.com/docs/place-self
       */
      "place-self": [{
        "place-self": ["auto", ...ae()]
      }],
      // Spacing
      /**
       * Padding
       * @see https://tailwindcss.com/docs/padding
       */
      p: [{
        p: z()
      }],
      /**
       * Padding Inline
       * @see https://tailwindcss.com/docs/padding
       */
      px: [{
        px: z()
      }],
      /**
       * Padding Block
       * @see https://tailwindcss.com/docs/padding
       */
      py: [{
        py: z()
      }],
      /**
       * Padding Inline Start
       * @see https://tailwindcss.com/docs/padding
       */
      ps: [{
        ps: z()
      }],
      /**
       * Padding Inline End
       * @see https://tailwindcss.com/docs/padding
       */
      pe: [{
        pe: z()
      }],
      /**
       * Padding Block Start
       * @see https://tailwindcss.com/docs/padding
       */
      pbs: [{
        pbs: z()
      }],
      /**
       * Padding Block End
       * @see https://tailwindcss.com/docs/padding
       */
      pbe: [{
        pbe: z()
      }],
      /**
       * Padding Top
       * @see https://tailwindcss.com/docs/padding
       */
      pt: [{
        pt: z()
      }],
      /**
       * Padding Right
       * @see https://tailwindcss.com/docs/padding
       */
      pr: [{
        pr: z()
      }],
      /**
       * Padding Bottom
       * @see https://tailwindcss.com/docs/padding
       */
      pb: [{
        pb: z()
      }],
      /**
       * Padding Left
       * @see https://tailwindcss.com/docs/padding
       */
      pl: [{
        pl: z()
      }],
      /**
       * Margin
       * @see https://tailwindcss.com/docs/margin
       */
      m: [{
        m: L()
      }],
      /**
       * Margin Inline
       * @see https://tailwindcss.com/docs/margin
       */
      mx: [{
        mx: L()
      }],
      /**
       * Margin Block
       * @see https://tailwindcss.com/docs/margin
       */
      my: [{
        my: L()
      }],
      /**
       * Margin Inline Start
       * @see https://tailwindcss.com/docs/margin
       */
      ms: [{
        ms: L()
      }],
      /**
       * Margin Inline End
       * @see https://tailwindcss.com/docs/margin
       */
      me: [{
        me: L()
      }],
      /**
       * Margin Block Start
       * @see https://tailwindcss.com/docs/margin
       */
      mbs: [{
        mbs: L()
      }],
      /**
       * Margin Block End
       * @see https://tailwindcss.com/docs/margin
       */
      mbe: [{
        mbe: L()
      }],
      /**
       * Margin Top
       * @see https://tailwindcss.com/docs/margin
       */
      mt: [{
        mt: L()
      }],
      /**
       * Margin Right
       * @see https://tailwindcss.com/docs/margin
       */
      mr: [{
        mr: L()
      }],
      /**
       * Margin Bottom
       * @see https://tailwindcss.com/docs/margin
       */
      mb: [{
        mb: L()
      }],
      /**
       * Margin Left
       * @see https://tailwindcss.com/docs/margin
       */
      ml: [{
        ml: L()
      }],
      /**
       * Space Between X
       * @see https://tailwindcss.com/docs/margin#adding-space-between-children
       */
      "space-x": [{
        "space-x": z()
      }],
      /**
       * Space Between X Reverse
       * @see https://tailwindcss.com/docs/margin#adding-space-between-children
       */
      "space-x-reverse": ["space-x-reverse"],
      /**
       * Space Between Y
       * @see https://tailwindcss.com/docs/margin#adding-space-between-children
       */
      "space-y": [{
        "space-y": z()
      }],
      /**
       * Space Between Y Reverse
       * @see https://tailwindcss.com/docs/margin#adding-space-between-children
       */
      "space-y-reverse": ["space-y-reverse"],
      // --------------
      // --- Sizing ---
      // --------------
      /**
       * Size
       * @see https://tailwindcss.com/docs/width#setting-both-width-and-height
       */
      size: [{
        size: ee()
      }],
      /**
       * Inline Size
       * @see https://tailwindcss.com/docs/inline-size
       */
      "inline-size": [{
        inline: ["auto", ...F()]
      }],
      /**
       * Min-Inline Size
       * @see https://tailwindcss.com/docs/min-inline-size
       */
      "min-inline-size": [{
        "min-inline": ["auto", ...F()]
      }],
      /**
       * Max-Inline Size
       * @see https://tailwindcss.com/docs/max-inline-size
       */
      "max-inline-size": [{
        "max-inline": ["none", ...F()]
      }],
      /**
       * Block Size
       * @see https://tailwindcss.com/docs/block-size
       */
      "block-size": [{
        block: ["auto", ...$()]
      }],
      /**
       * Min-Block Size
       * @see https://tailwindcss.com/docs/min-block-size
       */
      "min-block-size": [{
        "min-block": ["auto", ...$()]
      }],
      /**
       * Max-Block Size
       * @see https://tailwindcss.com/docs/max-block-size
       */
      "max-block-size": [{
        "max-block": ["none", ...$()]
      }],
      /**
       * Width
       * @see https://tailwindcss.com/docs/width
       */
      w: [{
        w: [v, "screen", ...ee()]
      }],
      /**
       * Min-Width
       * @see https://tailwindcss.com/docs/min-width
       */
      "min-w": [{
        "min-w": [
          v,
          "screen",
          /** Deprecated. @see https://github.com/tailwindlabs/tailwindcss.com/issues/2027#issuecomment-2620152757 */
          "none",
          ...ee()
        ]
      }],
      /**
       * Max-Width
       * @see https://tailwindcss.com/docs/max-width
       */
      "max-w": [{
        "max-w": [
          v,
          "screen",
          "none",
          /** Deprecated since Tailwind CSS v4.0.0. @see https://github.com/tailwindlabs/tailwindcss.com/issues/2027#issuecomment-2620152757 */
          "prose",
          /** Deprecated since Tailwind CSS v4.0.0. @see https://github.com/tailwindlabs/tailwindcss.com/issues/2027#issuecomment-2620152757 */
          {
            screen: [m]
          },
          ...ee()
        ]
      }],
      /**
       * Height
       * @see https://tailwindcss.com/docs/height
       */
      h: [{
        h: ["screen", "lh", ...ee()]
      }],
      /**
       * Min-Height
       * @see https://tailwindcss.com/docs/min-height
       */
      "min-h": [{
        "min-h": ["screen", "lh", "none", ...ee()]
      }],
      /**
       * Max-Height
       * @see https://tailwindcss.com/docs/max-height
       */
      "max-h": [{
        "max-h": ["screen", "lh", "none", ...ee()]
      }],
      // ------------------
      // --- Typography ---
      // ------------------
      /**
       * Font Size
       * @see https://tailwindcss.com/docs/font-size
       */
      "font-size": [{
        text: ["base", i, Lr, Ta]
      }],
      /**
       * Font Smoothing
       * @see https://tailwindcss.com/docs/font-smoothing
       */
      "font-smoothing": ["antialiased", "subpixel-antialiased"],
      /**
       * Font Style
       * @see https://tailwindcss.com/docs/font-style
       */
      "font-style": ["italic", "not-italic"],
      /**
       * Font Weight
       * @see https://tailwindcss.com/docs/font-weight
       */
      "font-weight": [{
        font: [c, kw, zw]
      }],
      /**
       * Font Stretch
       * @see https://tailwindcss.com/docs/font-stretch
       */
      "font-stretch": [{
        "font-stretch": ["ultra-condensed", "extra-condensed", "condensed", "semi-condensed", "normal", "semi-expanded", "expanded", "extra-expanded", "ultra-expanded", id, de]
      }],
      /**
       * Font Family
       * @see https://tailwindcss.com/docs/font-family
       */
      "font-family": [{
        font: [Lw, Uw, o]
      }],
      /**
       * Font Feature Settings
       * @see https://tailwindcss.com/docs/font-feature-settings
       */
      "font-features": [{
        "font-features": [de]
      }],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-normal": ["normal-nums"],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-ordinal": ["ordinal"],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-slashed-zero": ["slashed-zero"],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-figure": ["lining-nums", "oldstyle-nums"],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-spacing": ["proportional-nums", "tabular-nums"],
      /**
       * Font Variant Numeric
       * @see https://tailwindcss.com/docs/font-variant-numeric
       */
      "fvn-fraction": ["diagonal-fractions", "stacked-fractions"],
      /**
       * Letter Spacing
       * @see https://tailwindcss.com/docs/letter-spacing
       */
      tracking: [{
        tracking: [s, me, de]
      }],
      /**
       * Line Clamp
       * @see https://tailwindcss.com/docs/line-clamp
       */
      "line-clamp": [{
        "line-clamp": [_e, "none", me, gy]
      }],
      /**
       * Line Height
       * @see https://tailwindcss.com/docs/line-height
       */
      leading: [{
        leading: [
          "none",
          /** Deprecated since Tailwind CSS v4.0.0. @see https://github.com/tailwindlabs/tailwindcss.com/issues/2027#issuecomment-2620152757 */
          d,
          ...z()
        ]
      }],
      /**
       * List Style Image
       * @see https://tailwindcss.com/docs/list-style-image
       */
      "list-image": [{
        "list-image": ["none", me, de]
      }],
      /**
       * List Style Position
       * @see https://tailwindcss.com/docs/list-style-position
       */
      "list-style-position": [{
        list: ["inside", "outside"]
      }],
      /**
       * List Style Type
       * @see https://tailwindcss.com/docs/list-style-type
       */
      "list-style-type": [{
        list: ["disc", "decimal", "none", me, de]
      }],
      /**
       * Text Alignment
       * @see https://tailwindcss.com/docs/text-align
       */
      "text-alignment": [{
        text: ["left", "center", "right", "justify", "start", "end"]
      }],
      /**
       * Placeholder Color
       * @deprecated since Tailwind CSS v3.0.0
       * @see https://v3.tailwindcss.com/docs/placeholder-color
       */
      "placeholder-color": [{
        placeholder: Y()
      }],
      /**
       * Text Color
       * @see https://tailwindcss.com/docs/text-color
       */
      "text-color": [{
        text: Y()
      }],
      /**
       * Text Decoration
       * @see https://tailwindcss.com/docs/text-decoration
       */
      "text-decoration": ["underline", "overline", "line-through", "no-underline"],
      /**
       * Text Decoration Style
       * @see https://tailwindcss.com/docs/text-decoration-style
       */
      "text-decoration-style": [{
        decoration: [...ne(), "wavy"]
      }],
      /**
       * Text Decoration Thickness
       * @see https://tailwindcss.com/docs/text-decoration-thickness
       */
      "text-decoration-thickness": [{
        decoration: [_e, "from-font", "auto", me, Ta]
      }],
      /**
       * Text Decoration Color
       * @see https://tailwindcss.com/docs/text-decoration-color
       */
      "text-decoration-color": [{
        decoration: Y()
      }],
      /**
       * Text Underline Offset
       * @see https://tailwindcss.com/docs/text-underline-offset
       */
      "underline-offset": [{
        "underline-offset": [_e, "auto", me, de]
      }],
      /**
       * Text Transform
       * @see https://tailwindcss.com/docs/text-transform
       */
      "text-transform": ["uppercase", "lowercase", "capitalize", "normal-case"],
      /**
       * Text Overflow
       * @see https://tailwindcss.com/docs/text-overflow
       */
      "text-overflow": ["truncate", "text-ellipsis", "text-clip"],
      /**
       * Text Wrap
       * @see https://tailwindcss.com/docs/text-wrap
       */
      "text-wrap": [{
        text: ["wrap", "nowrap", "balance", "pretty"]
      }],
      /**
       * Text Indent
       * @see https://tailwindcss.com/docs/text-indent
       */
      indent: [{
        indent: z()
      }],
      /**
       * Tab Size
       * @see https://tailwindcss.com/docs/tab-size
       */
      "tab-size": [{
        tab: [zn, me, de]
      }],
      /**
       * Vertical Alignment
       * @see https://tailwindcss.com/docs/vertical-align
       */
      "vertical-align": [{
        align: ["baseline", "top", "middle", "bottom", "text-top", "text-bottom", "sub", "super", me, de]
      }],
      /**
       * Whitespace
       * @see https://tailwindcss.com/docs/whitespace
       */
      whitespace: [{
        whitespace: ["normal", "nowrap", "pre", "pre-line", "pre-wrap", "break-spaces"]
      }],
      /**
       * Word Break
       * @see https://tailwindcss.com/docs/word-break
       */
      break: [{
        break: ["normal", "words", "all", "keep"]
      }],
      /**
       * Overflow Wrap
       * @see https://tailwindcss.com/docs/overflow-wrap
       */
      wrap: [{
        wrap: ["break-word", "anywhere", "normal"]
      }],
      /**
       * Hyphens
       * @see https://tailwindcss.com/docs/hyphens
       */
      hyphens: [{
        hyphens: ["none", "manual", "auto"]
      }],
      /**
       * Content
       * @see https://tailwindcss.com/docs/content
       */
      content: [{
        content: ["none", me, de]
      }],
      // -------------------
      // --- Backgrounds ---
      // -------------------
      /**
       * Background Attachment
       * @see https://tailwindcss.com/docs/background-attachment
       */
      "bg-attachment": [{
        bg: ["fixed", "local", "scroll"]
      }],
      /**
       * Background Clip
       * @see https://tailwindcss.com/docs/background-clip
       */
      "bg-clip": [{
        "bg-clip": ["border", "padding", "content", "text"]
      }],
      /**
       * Background Origin
       * @see https://tailwindcss.com/docs/background-origin
       */
      "bg-origin": [{
        "bg-origin": ["border", "padding", "content"]
      }],
      /**
       * Background Position
       * @see https://tailwindcss.com/docs/background-position
       */
      "bg-position": [{
        bg: ge()
      }],
      /**
       * Background Repeat
       * @see https://tailwindcss.com/docs/background-repeat
       */
      "bg-repeat": [{
        bg: we()
      }],
      /**
       * Background Size
       * @see https://tailwindcss.com/docs/background-size
       */
      "bg-size": [{
        bg: je()
      }],
      /**
       * Background Image
       * @see https://tailwindcss.com/docs/background-image
       */
      "bg-image": [{
        bg: ["none", {
          linear: [{
            to: ["t", "tr", "r", "br", "b", "bl", "l", "tl"]
          }, zn, me, de],
          radial: ["", me, de],
          conic: ["", zn, me, de]
        }, Bw, jw]
      }],
      /**
       * Background Color
       * @see https://tailwindcss.com/docs/background-color
       */
      "bg-color": [{
        bg: Y()
      }],
      /**
       * Gradient Color Stops From Position
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-from-pos": [{
        from: M()
      }],
      /**
       * Gradient Color Stops Via Position
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-via-pos": [{
        via: M()
      }],
      /**
       * Gradient Color Stops To Position
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-to-pos": [{
        to: M()
      }],
      /**
       * Gradient Color Stops From
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-from": [{
        from: Y()
      }],
      /**
       * Gradient Color Stops Via
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-via": [{
        via: Y()
      }],
      /**
       * Gradient Color Stops To
       * @see https://tailwindcss.com/docs/gradient-color-stops
       */
      "gradient-to": [{
        to: Y()
      }],
      // ---------------
      // --- Borders ---
      // ---------------
      /**
       * Border Radius
       * @see https://tailwindcss.com/docs/border-radius
       */
      rounded: [{
        rounded: X()
      }],
      /**
       * Border Radius Start
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-s": [{
        "rounded-s": X()
      }],
      /**
       * Border Radius End
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-e": [{
        "rounded-e": X()
      }],
      /**
       * Border Radius Top
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-t": [{
        "rounded-t": X()
      }],
      /**
       * Border Radius Right
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-r": [{
        "rounded-r": X()
      }],
      /**
       * Border Radius Bottom
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-b": [{
        "rounded-b": X()
      }],
      /**
       * Border Radius Left
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-l": [{
        "rounded-l": X()
      }],
      /**
       * Border Radius Start Start
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-ss": [{
        "rounded-ss": X()
      }],
      /**
       * Border Radius Start End
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-se": [{
        "rounded-se": X()
      }],
      /**
       * Border Radius End End
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-ee": [{
        "rounded-ee": X()
      }],
      /**
       * Border Radius End Start
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-es": [{
        "rounded-es": X()
      }],
      /**
       * Border Radius Top Left
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-tl": [{
        "rounded-tl": X()
      }],
      /**
       * Border Radius Top Right
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-tr": [{
        "rounded-tr": X()
      }],
      /**
       * Border Radius Bottom Right
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-br": [{
        "rounded-br": X()
      }],
      /**
       * Border Radius Bottom Left
       * @see https://tailwindcss.com/docs/border-radius
       */
      "rounded-bl": [{
        "rounded-bl": X()
      }],
      /**
       * Border Width
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w": [{
        border: te()
      }],
      /**
       * Border Width Inline
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-x": [{
        "border-x": te()
      }],
      /**
       * Border Width Block
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-y": [{
        "border-y": te()
      }],
      /**
       * Border Width Inline Start
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-s": [{
        "border-s": te()
      }],
      /**
       * Border Width Inline End
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-e": [{
        "border-e": te()
      }],
      /**
       * Border Width Block Start
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-bs": [{
        "border-bs": te()
      }],
      /**
       * Border Width Block End
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-be": [{
        "border-be": te()
      }],
      /**
       * Border Width Top
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-t": [{
        "border-t": te()
      }],
      /**
       * Border Width Right
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-r": [{
        "border-r": te()
      }],
      /**
       * Border Width Bottom
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-b": [{
        "border-b": te()
      }],
      /**
       * Border Width Left
       * @see https://tailwindcss.com/docs/border-width
       */
      "border-w-l": [{
        "border-l": te()
      }],
      /**
       * Divide Width X
       * @see https://tailwindcss.com/docs/border-width#between-children
       */
      "divide-x": [{
        "divide-x": te()
      }],
      /**
       * Divide Width X Reverse
       * @see https://tailwindcss.com/docs/border-width#between-children
       */
      "divide-x-reverse": ["divide-x-reverse"],
      /**
       * Divide Width Y
       * @see https://tailwindcss.com/docs/border-width#between-children
       */
      "divide-y": [{
        "divide-y": te()
      }],
      /**
       * Divide Width Y Reverse
       * @see https://tailwindcss.com/docs/border-width#between-children
       */
      "divide-y-reverse": ["divide-y-reverse"],
      /**
       * Border Style
       * @see https://tailwindcss.com/docs/border-style
       */
      "border-style": [{
        border: [...ne(), "hidden", "none"]
      }],
      /**
       * Divide Style
       * @see https://tailwindcss.com/docs/border-style#setting-the-divider-style
       */
      "divide-style": [{
        divide: [...ne(), "hidden", "none"]
      }],
      /**
       * Border Color
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color": [{
        border: Y()
      }],
      /**
       * Border Color Inline
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-x": [{
        "border-x": Y()
      }],
      /**
       * Border Color Block
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-y": [{
        "border-y": Y()
      }],
      /**
       * Border Color Inline Start
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-s": [{
        "border-s": Y()
      }],
      /**
       * Border Color Inline End
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-e": [{
        "border-e": Y()
      }],
      /**
       * Border Color Block Start
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-bs": [{
        "border-bs": Y()
      }],
      /**
       * Border Color Block End
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-be": [{
        "border-be": Y()
      }],
      /**
       * Border Color Top
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-t": [{
        "border-t": Y()
      }],
      /**
       * Border Color Right
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-r": [{
        "border-r": Y()
      }],
      /**
       * Border Color Bottom
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-b": [{
        "border-b": Y()
      }],
      /**
       * Border Color Left
       * @see https://tailwindcss.com/docs/border-color
       */
      "border-color-l": [{
        "border-l": Y()
      }],
      /**
       * Divide Color
       * @see https://tailwindcss.com/docs/divide-color
       */
      "divide-color": [{
        divide: Y()
      }],
      /**
       * Outline Style
       * @see https://tailwindcss.com/docs/outline-style
       */
      "outline-style": [{
        outline: [...ne(), "none", "hidden"]
      }],
      /**
       * Outline Offset
       * @see https://tailwindcss.com/docs/outline-offset
       */
      "outline-offset": [{
        "outline-offset": [_e, me, de]
      }],
      /**
       * Outline Width
       * @see https://tailwindcss.com/docs/outline-width
       */
      "outline-w": [{
        outline: ["", _e, Lr, Ta]
      }],
      /**
       * Outline Color
       * @see https://tailwindcss.com/docs/outline-color
       */
      "outline-color": [{
        outline: Y()
      }],
      // ---------------
      // --- Effects ---
      // ---------------
      /**
       * Box Shadow
       * @see https://tailwindcss.com/docs/box-shadow
       */
      shadow: [{
        shadow: [
          // Deprecated since Tailwind CSS v4.0.0
          "",
          // Deprecated since Tailwind CSS v4.0.0
          "inner",
          "none",
          b,
          Dc,
          Mc
        ]
      }],
      /**
       * Box Shadow Color
       * @see https://tailwindcss.com/docs/box-shadow#setting-the-shadow-color
       */
      "shadow-color": [{
        shadow: Y()
      }],
      /**
       * Inset Box Shadow
       * @see https://tailwindcss.com/docs/box-shadow#adding-an-inset-shadow
       */
      "inset-shadow": [{
        "inset-shadow": ["none", h, Dc, Mc]
      }],
      /**
       * Inset Box Shadow Color
       * @see https://tailwindcss.com/docs/box-shadow#setting-the-inset-shadow-color
       */
      "inset-shadow-color": [{
        "inset-shadow": Y()
      }],
      /**
       * Ring Width
       * @see https://tailwindcss.com/docs/box-shadow#adding-a-ring
       */
      "ring-w": [{
        ring: te()
      }],
      /**
       * Ring Width Inset
       * @see https://v3.tailwindcss.com/docs/ring-width#inset-rings
       * @deprecated since Tailwind CSS v4.0.0
       * @see https://github.com/tailwindlabs/tailwindcss/blob/v4.0.0/packages/tailwindcss/src/utilities.ts#L4158
       */
      "ring-w-inset": ["ring-inset"],
      /**
       * Ring Color
       * @see https://tailwindcss.com/docs/box-shadow#setting-the-ring-color
       */
      "ring-color": [{
        ring: Y()
      }],
      /**
       * Ring Offset Width
       * @see https://v3.tailwindcss.com/docs/ring-offset-width
       * @deprecated since Tailwind CSS v4.0.0
       * @see https://github.com/tailwindlabs/tailwindcss/blob/v4.0.0/packages/tailwindcss/src/utilities.ts#L4158
       */
      "ring-offset-w": [{
        "ring-offset": [_e, Ta]
      }],
      /**
       * Ring Offset Color
       * @see https://v3.tailwindcss.com/docs/ring-offset-color
       * @deprecated since Tailwind CSS v4.0.0
       * @see https://github.com/tailwindlabs/tailwindcss/blob/v4.0.0/packages/tailwindcss/src/utilities.ts#L4158
       */
      "ring-offset-color": [{
        "ring-offset": Y()
      }],
      /**
       * Inset Ring Width
       * @see https://tailwindcss.com/docs/box-shadow#adding-an-inset-ring
       */
      "inset-ring-w": [{
        "inset-ring": te()
      }],
      /**
       * Inset Ring Color
       * @see https://tailwindcss.com/docs/box-shadow#setting-the-inset-ring-color
       */
      "inset-ring-color": [{
        "inset-ring": Y()
      }],
      /**
       * Text Shadow
       * @see https://tailwindcss.com/docs/text-shadow
       */
      "text-shadow": [{
        "text-shadow": ["none", E, Dc, Mc]
      }],
      /**
       * Text Shadow Color
       * @see https://tailwindcss.com/docs/text-shadow#setting-the-shadow-color
       */
      "text-shadow-color": [{
        "text-shadow": Y()
      }],
      /**
       * Opacity
       * @see https://tailwindcss.com/docs/opacity
       */
      opacity: [{
        opacity: [_e, me, de]
      }],
      /**
       * Mix Blend Mode
       * @see https://tailwindcss.com/docs/mix-blend-mode
       */
      "mix-blend": [{
        "mix-blend": [...be(), "plus-darker", "plus-lighter"]
      }],
      /**
       * Background Blend Mode
       * @see https://tailwindcss.com/docs/background-blend-mode
       */
      "bg-blend": [{
        "bg-blend": be()
      }],
      /**
       * Mask Clip
       * @see https://tailwindcss.com/docs/mask-clip
       */
      "mask-clip": [{
        "mask-clip": ["border", "padding", "content", "fill", "stroke", "view"]
      }, "mask-no-clip"],
      /**
       * Mask Composite
       * @see https://tailwindcss.com/docs/mask-composite
       */
      "mask-composite": [{
        mask: ["add", "subtract", "intersect", "exclude"]
      }],
      /**
       * Mask Image
       * @see https://tailwindcss.com/docs/mask-image
       */
      "mask-image-linear-pos": [{
        "mask-linear": [_e]
      }],
      "mask-image-linear-from-pos": [{
        "mask-linear-from": ve()
      }],
      "mask-image-linear-to-pos": [{
        "mask-linear-to": ve()
      }],
      "mask-image-linear-from-color": [{
        "mask-linear-from": Y()
      }],
      "mask-image-linear-to-color": [{
        "mask-linear-to": Y()
      }],
      "mask-image-t-from-pos": [{
        "mask-t-from": ve()
      }],
      "mask-image-t-to-pos": [{
        "mask-t-to": ve()
      }],
      "mask-image-t-from-color": [{
        "mask-t-from": Y()
      }],
      "mask-image-t-to-color": [{
        "mask-t-to": Y()
      }],
      "mask-image-r-from-pos": [{
        "mask-r-from": ve()
      }],
      "mask-image-r-to-pos": [{
        "mask-r-to": ve()
      }],
      "mask-image-r-from-color": [{
        "mask-r-from": Y()
      }],
      "mask-image-r-to-color": [{
        "mask-r-to": Y()
      }],
      "mask-image-b-from-pos": [{
        "mask-b-from": ve()
      }],
      "mask-image-b-to-pos": [{
        "mask-b-to": ve()
      }],
      "mask-image-b-from-color": [{
        "mask-b-from": Y()
      }],
      "mask-image-b-to-color": [{
        "mask-b-to": Y()
      }],
      "mask-image-l-from-pos": [{
        "mask-l-from": ve()
      }],
      "mask-image-l-to-pos": [{
        "mask-l-to": ve()
      }],
      "mask-image-l-from-color": [{
        "mask-l-from": Y()
      }],
      "mask-image-l-to-color": [{
        "mask-l-to": Y()
      }],
      "mask-image-x-from-pos": [{
        "mask-x-from": ve()
      }],
      "mask-image-x-to-pos": [{
        "mask-x-to": ve()
      }],
      "mask-image-x-from-color": [{
        "mask-x-from": Y()
      }],
      "mask-image-x-to-color": [{
        "mask-x-to": Y()
      }],
      "mask-image-y-from-pos": [{
        "mask-y-from": ve()
      }],
      "mask-image-y-to-pos": [{
        "mask-y-to": ve()
      }],
      "mask-image-y-from-color": [{
        "mask-y-from": Y()
      }],
      "mask-image-y-to-color": [{
        "mask-y-to": Y()
      }],
      "mask-image-radial": [{
        "mask-radial": [me, de]
      }],
      "mask-image-radial-from-pos": [{
        "mask-radial-from": ve()
      }],
      "mask-image-radial-to-pos": [{
        "mask-radial-to": ve()
      }],
      "mask-image-radial-from-color": [{
        "mask-radial-from": Y()
      }],
      "mask-image-radial-to-color": [{
        "mask-radial-to": Y()
      }],
      "mask-image-radial-shape": [{
        "mask-radial": ["circle", "ellipse"]
      }],
      "mask-image-radial-size": [{
        "mask-radial": [{
          closest: ["side", "corner"],
          farthest: ["side", "corner"]
        }]
      }],
      "mask-image-radial-pos": [{
        "mask-radial-at": N()
      }],
      "mask-image-conic-pos": [{
        "mask-conic": [_e]
      }],
      "mask-image-conic-from-pos": [{
        "mask-conic-from": ve()
      }],
      "mask-image-conic-to-pos": [{
        "mask-conic-to": ve()
      }],
      "mask-image-conic-from-color": [{
        "mask-conic-from": Y()
      }],
      "mask-image-conic-to-color": [{
        "mask-conic-to": Y()
      }],
      /**
       * Mask Mode
       * @see https://tailwindcss.com/docs/mask-mode
       */
      "mask-mode": [{
        mask: ["alpha", "luminance", "match"]
      }],
      /**
       * Mask Origin
       * @see https://tailwindcss.com/docs/mask-origin
       */
      "mask-origin": [{
        "mask-origin": ["border", "padding", "content", "fill", "stroke", "view"]
      }],
      /**
       * Mask Position
       * @see https://tailwindcss.com/docs/mask-position
       */
      "mask-position": [{
        mask: ge()
      }],
      /**
       * Mask Repeat
       * @see https://tailwindcss.com/docs/mask-repeat
       */
      "mask-repeat": [{
        mask: we()
      }],
      /**
       * Mask Size
       * @see https://tailwindcss.com/docs/mask-size
       */
      "mask-size": [{
        mask: je()
      }],
      /**
       * Mask Type
       * @see https://tailwindcss.com/docs/mask-type
       */
      "mask-type": [{
        "mask-type": ["alpha", "luminance"]
      }],
      /**
       * Mask Image
       * @see https://tailwindcss.com/docs/mask-image
       */
      "mask-image": [{
        mask: ["none", me, de]
      }],
      // ---------------
      // --- Filters ---
      // ---------------
      /**
       * Filter
       * @see https://tailwindcss.com/docs/filter
       */
      filter: [{
        filter: [
          // Deprecated since Tailwind CSS v3.0.0
          "",
          "none",
          me,
          de
        ]
      }],
      /**
       * Blur
       * @see https://tailwindcss.com/docs/blur
       */
      blur: [{
        blur: ce()
      }],
      /**
       * Brightness
       * @see https://tailwindcss.com/docs/brightness
       */
      brightness: [{
        brightness: [_e, me, de]
      }],
      /**
       * Contrast
       * @see https://tailwindcss.com/docs/contrast
       */
      contrast: [{
        contrast: [_e, me, de]
      }],
      /**
       * Drop Shadow
       * @see https://tailwindcss.com/docs/drop-shadow
       */
      "drop-shadow": [{
        "drop-shadow": [
          // Deprecated since Tailwind CSS v4.0.0
          "",
          "none",
          x,
          Dc,
          Mc
        ]
      }],
      /**
       * Drop Shadow Color
       * @see https://tailwindcss.com/docs/filter-drop-shadow#setting-the-shadow-color
       */
      "drop-shadow-color": [{
        "drop-shadow": Y()
      }],
      /**
       * Grayscale
       * @see https://tailwindcss.com/docs/grayscale
       */
      grayscale: [{
        grayscale: ["", _e, me, de]
      }],
      /**
       * Hue Rotate
       * @see https://tailwindcss.com/docs/hue-rotate
       */
      "hue-rotate": [{
        "hue-rotate": [_e, me, de]
      }],
      /**
       * Invert
       * @see https://tailwindcss.com/docs/invert
       */
      invert: [{
        invert: ["", _e, me, de]
      }],
      /**
       * Saturate
       * @see https://tailwindcss.com/docs/saturate
       */
      saturate: [{
        saturate: [_e, me, de]
      }],
      /**
       * Sepia
       * @see https://tailwindcss.com/docs/sepia
       */
      sepia: [{
        sepia: ["", _e, me, de]
      }],
      /**
       * Backdrop Filter
       * @see https://tailwindcss.com/docs/backdrop-filter
       */
      "backdrop-filter": [{
        "backdrop-filter": [
          // Deprecated since Tailwind CSS v3.0.0
          "",
          "none",
          me,
          de
        ]
      }],
      /**
       * Backdrop Blur
       * @see https://tailwindcss.com/docs/backdrop-blur
       */
      "backdrop-blur": [{
        "backdrop-blur": ce()
      }],
      /**
       * Backdrop Brightness
       * @see https://tailwindcss.com/docs/backdrop-brightness
       */
      "backdrop-brightness": [{
        "backdrop-brightness": [_e, me, de]
      }],
      /**
       * Backdrop Contrast
       * @see https://tailwindcss.com/docs/backdrop-contrast
       */
      "backdrop-contrast": [{
        "backdrop-contrast": [_e, me, de]
      }],
      /**
       * Backdrop Grayscale
       * @see https://tailwindcss.com/docs/backdrop-grayscale
       */
      "backdrop-grayscale": [{
        "backdrop-grayscale": ["", _e, me, de]
      }],
      /**
       * Backdrop Hue Rotate
       * @see https://tailwindcss.com/docs/backdrop-hue-rotate
       */
      "backdrop-hue-rotate": [{
        "backdrop-hue-rotate": [_e, me, de]
      }],
      /**
       * Backdrop Invert
       * @see https://tailwindcss.com/docs/backdrop-invert
       */
      "backdrop-invert": [{
        "backdrop-invert": ["", _e, me, de]
      }],
      /**
       * Backdrop Opacity
       * @see https://tailwindcss.com/docs/backdrop-opacity
       */
      "backdrop-opacity": [{
        "backdrop-opacity": [_e, me, de]
      }],
      /**
       * Backdrop Saturate
       * @see https://tailwindcss.com/docs/backdrop-saturate
       */
      "backdrop-saturate": [{
        "backdrop-saturate": [_e, me, de]
      }],
      /**
       * Backdrop Sepia
       * @see https://tailwindcss.com/docs/backdrop-sepia
       */
      "backdrop-sepia": [{
        "backdrop-sepia": ["", _e, me, de]
      }],
      // --------------
      // --- Tables ---
      // --------------
      /**
       * Border Collapse
       * @see https://tailwindcss.com/docs/border-collapse
       */
      "border-collapse": [{
        border: ["collapse", "separate"]
      }],
      /**
       * Border Spacing
       * @see https://tailwindcss.com/docs/border-spacing
       */
      "border-spacing": [{
        "border-spacing": z()
      }],
      /**
       * Border Spacing X
       * @see https://tailwindcss.com/docs/border-spacing
       */
      "border-spacing-x": [{
        "border-spacing-x": z()
      }],
      /**
       * Border Spacing Y
       * @see https://tailwindcss.com/docs/border-spacing
       */
      "border-spacing-y": [{
        "border-spacing-y": z()
      }],
      /**
       * Table Layout
       * @see https://tailwindcss.com/docs/table-layout
       */
      "table-layout": [{
        table: ["auto", "fixed"]
      }],
      /**
       * Caption Side
       * @see https://tailwindcss.com/docs/caption-side
       */
      caption: [{
        caption: ["top", "bottom"]
      }],
      // ---------------------------------
      // --- Transitions and Animation ---
      // ---------------------------------
      /**
       * Transition Property
       * @see https://tailwindcss.com/docs/transition-property
       */
      transition: [{
        transition: ["", "all", "colors", "opacity", "shadow", "transform", "none", me, de]
      }],
      /**
       * Transition Behavior
       * @see https://tailwindcss.com/docs/transition-behavior
       */
      "transition-behavior": [{
        transition: ["normal", "discrete"]
      }],
      /**
       * Transition Duration
       * @see https://tailwindcss.com/docs/transition-duration
       */
      duration: [{
        duration: [_e, "initial", me, de]
      }],
      /**
       * Transition Timing Function
       * @see https://tailwindcss.com/docs/transition-timing-function
       */
      ease: [{
        ease: ["linear", "initial", _, me, de]
      }],
      /**
       * Transition Delay
       * @see https://tailwindcss.com/docs/transition-delay
       */
      delay: [{
        delay: [_e, me, de]
      }],
      /**
       * Animation
       * @see https://tailwindcss.com/docs/animation
       */
      animate: [{
        animate: ["none", A, me, de]
      }],
      // ------------------
      // --- Transforms ---
      // ------------------
      /**
       * Backface Visibility
       * @see https://tailwindcss.com/docs/backface-visibility
       */
      backface: [{
        backface: ["hidden", "visible"]
      }],
      /**
       * Perspective
       * @see https://tailwindcss.com/docs/perspective
       */
      perspective: [{
        perspective: [w, me, de]
      }],
      /**
       * Perspective Origin
       * @see https://tailwindcss.com/docs/perspective-origin
       */
      "perspective-origin": [{
        "perspective-origin": q()
      }],
      /**
       * Rotate
       * @see https://tailwindcss.com/docs/rotate
       */
      rotate: [{
        rotate: ie()
      }],
      /**
       * Rotate X
       * @see https://tailwindcss.com/docs/rotate
       */
      "rotate-x": [{
        "rotate-x": ie()
      }],
      /**
       * Rotate Y
       * @see https://tailwindcss.com/docs/rotate
       */
      "rotate-y": [{
        "rotate-y": ie()
      }],
      /**
       * Rotate Z
       * @see https://tailwindcss.com/docs/rotate
       */
      "rotate-z": [{
        "rotate-z": ie()
      }],
      /**
       * Scale
       * @see https://tailwindcss.com/docs/scale
       */
      scale: [{
        scale: se()
      }],
      /**
       * Scale X
       * @see https://tailwindcss.com/docs/scale
       */
      "scale-x": [{
        "scale-x": se()
      }],
      /**
       * Scale Y
       * @see https://tailwindcss.com/docs/scale
       */
      "scale-y": [{
        "scale-y": se()
      }],
      /**
       * Scale Z
       * @see https://tailwindcss.com/docs/scale
       */
      "scale-z": [{
        "scale-z": se()
      }],
      /**
       * Scale 3D
       * @see https://tailwindcss.com/docs/scale
       */
      "scale-3d": ["scale-3d"],
      /**
       * Skew
       * @see https://tailwindcss.com/docs/skew
       */
      skew: [{
        skew: ye()
      }],
      /**
       * Skew X
       * @see https://tailwindcss.com/docs/skew
       */
      "skew-x": [{
        "skew-x": ye()
      }],
      /**
       * Skew Y
       * @see https://tailwindcss.com/docs/skew
       */
      "skew-y": [{
        "skew-y": ye()
      }],
      /**
       * Transform
       * @see https://tailwindcss.com/docs/transform
       */
      transform: [{
        transform: [me, de, "", "none", "gpu", "cpu"]
      }],
      /**
       * Transform Origin
       * @see https://tailwindcss.com/docs/transform-origin
       */
      "transform-origin": [{
        origin: q()
      }],
      /**
       * Transform Style
       * @see https://tailwindcss.com/docs/transform-style
       */
      "transform-style": [{
        transform: ["3d", "flat"]
      }],
      /**
       * Translate
       * @see https://tailwindcss.com/docs/translate
       */
      translate: [{
        translate: Ae()
      }],
      /**
       * Translate X
       * @see https://tailwindcss.com/docs/translate
       */
      "translate-x": [{
        "translate-x": Ae()
      }],
      /**
       * Translate Y
       * @see https://tailwindcss.com/docs/translate
       */
      "translate-y": [{
        "translate-y": Ae()
      }],
      /**
       * Translate Z
       * @see https://tailwindcss.com/docs/translate
       */
      "translate-z": [{
        "translate-z": Ae()
      }],
      /**
       * Translate None
       * @see https://tailwindcss.com/docs/translate
       */
      "translate-none": ["translate-none"],
      /**
       * Zoom
       * @see https://tailwindcss.com/docs/zoom
       */
      zoom: [{
        zoom: [zn, me, de]
      }],
      // ---------------------
      // --- Interactivity ---
      // ---------------------
      /**
       * Accent Color
       * @see https://tailwindcss.com/docs/accent-color
       */
      accent: [{
        accent: Y()
      }],
      /**
       * Appearance
       * @see https://tailwindcss.com/docs/appearance
       */
      appearance: [{
        appearance: ["none", "auto"]
      }],
      /**
       * Caret Color
       * @see https://tailwindcss.com/docs/just-in-time-mode#caret-color-utilities
       */
      "caret-color": [{
        caret: Y()
      }],
      /**
       * Color Scheme
       * @see https://tailwindcss.com/docs/color-scheme
       */
      "color-scheme": [{
        scheme: ["normal", "dark", "light", "light-dark", "only-dark", "only-light"]
      }],
      /**
       * Cursor
       * @see https://tailwindcss.com/docs/cursor
       */
      cursor: [{
        cursor: ["auto", "default", "pointer", "wait", "text", "move", "help", "not-allowed", "none", "context-menu", "progress", "cell", "crosshair", "vertical-text", "alias", "copy", "no-drop", "grab", "grabbing", "all-scroll", "col-resize", "row-resize", "n-resize", "e-resize", "s-resize", "w-resize", "ne-resize", "nw-resize", "se-resize", "sw-resize", "ew-resize", "ns-resize", "nesw-resize", "nwse-resize", "zoom-in", "zoom-out", me, de]
      }],
      /**
       * Field Sizing
       * @see https://tailwindcss.com/docs/field-sizing
       */
      "field-sizing": [{
        "field-sizing": ["fixed", "content"]
      }],
      /**
       * Pointer Events
       * @see https://tailwindcss.com/docs/pointer-events
       */
      "pointer-events": [{
        "pointer-events": ["auto", "none"]
      }],
      /**
       * Resize
       * @see https://tailwindcss.com/docs/resize
       */
      resize: [{
        resize: ["none", "", "y", "x"]
      }],
      /**
       * Scroll Behavior
       * @see https://tailwindcss.com/docs/scroll-behavior
       */
      "scroll-behavior": [{
        scroll: ["auto", "smooth"]
      }],
      /**
       * Scrollbar Thumb Color
       * @see https://tailwindcss.com/docs/scrollbar-color
       */
      "scrollbar-thumb-color": [{
        "scrollbar-thumb": Y()
      }],
      /**
       * Scrollbar Track Color
       * @see https://tailwindcss.com/docs/scrollbar-color
       */
      "scrollbar-track-color": [{
        "scrollbar-track": Y()
      }],
      /**
       * Scrollbar Gutter
       * @see https://tailwindcss.com/docs/scrollbar-gutter
       */
      "scrollbar-gutter": [{
        "scrollbar-gutter": ["auto", "stable", "both"]
      }],
      /**
       * Scrollbar Width
       * @see https://tailwindcss.com/docs/scrollbar-width
       */
      "scrollbar-w": [{
        scrollbar: ["auto", "thin", "none"]
      }],
      /**
       * Scroll Margin
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-m": [{
        "scroll-m": z()
      }],
      /**
       * Scroll Margin Inline
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mx": [{
        "scroll-mx": z()
      }],
      /**
       * Scroll Margin Block
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-my": [{
        "scroll-my": z()
      }],
      /**
       * Scroll Margin Inline Start
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-ms": [{
        "scroll-ms": z()
      }],
      /**
       * Scroll Margin Inline End
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-me": [{
        "scroll-me": z()
      }],
      /**
       * Scroll Margin Block Start
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mbs": [{
        "scroll-mbs": z()
      }],
      /**
       * Scroll Margin Block End
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mbe": [{
        "scroll-mbe": z()
      }],
      /**
       * Scroll Margin Top
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mt": [{
        "scroll-mt": z()
      }],
      /**
       * Scroll Margin Right
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mr": [{
        "scroll-mr": z()
      }],
      /**
       * Scroll Margin Bottom
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-mb": [{
        "scroll-mb": z()
      }],
      /**
       * Scroll Margin Left
       * @see https://tailwindcss.com/docs/scroll-margin
       */
      "scroll-ml": [{
        "scroll-ml": z()
      }],
      /**
       * Scroll Padding
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-p": [{
        "scroll-p": z()
      }],
      /**
       * Scroll Padding Inline
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-px": [{
        "scroll-px": z()
      }],
      /**
       * Scroll Padding Block
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-py": [{
        "scroll-py": z()
      }],
      /**
       * Scroll Padding Inline Start
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-ps": [{
        "scroll-ps": z()
      }],
      /**
       * Scroll Padding Inline End
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pe": [{
        "scroll-pe": z()
      }],
      /**
       * Scroll Padding Block Start
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pbs": [{
        "scroll-pbs": z()
      }],
      /**
       * Scroll Padding Block End
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pbe": [{
        "scroll-pbe": z()
      }],
      /**
       * Scroll Padding Top
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pt": [{
        "scroll-pt": z()
      }],
      /**
       * Scroll Padding Right
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pr": [{
        "scroll-pr": z()
      }],
      /**
       * Scroll Padding Bottom
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pb": [{
        "scroll-pb": z()
      }],
      /**
       * Scroll Padding Left
       * @see https://tailwindcss.com/docs/scroll-padding
       */
      "scroll-pl": [{
        "scroll-pl": z()
      }],
      /**
       * Scroll Snap Align
       * @see https://tailwindcss.com/docs/scroll-snap-align
       */
      "snap-align": [{
        snap: ["start", "end", "center", "align-none"]
      }],
      /**
       * Scroll Snap Stop
       * @see https://tailwindcss.com/docs/scroll-snap-stop
       */
      "snap-stop": [{
        snap: ["normal", "always"]
      }],
      /**
       * Scroll Snap Type
       * @see https://tailwindcss.com/docs/scroll-snap-type
       */
      "snap-type": [{
        snap: ["none", "x", "y", "both"]
      }],
      /**
       * Scroll Snap Type Strictness
       * @see https://tailwindcss.com/docs/scroll-snap-type
       */
      "snap-strictness": [{
        snap: ["mandatory", "proximity"]
      }],
      /**
       * Touch Action
       * @see https://tailwindcss.com/docs/touch-action
       */
      touch: [{
        touch: ["auto", "none", "manipulation"]
      }],
      /**
       * Touch Action X
       * @see https://tailwindcss.com/docs/touch-action
       */
      "touch-x": [{
        "touch-pan": ["x", "left", "right"]
      }],
      /**
       * Touch Action Y
       * @see https://tailwindcss.com/docs/touch-action
       */
      "touch-y": [{
        "touch-pan": ["y", "up", "down"]
      }],
      /**
       * Touch Action Pinch Zoom
       * @see https://tailwindcss.com/docs/touch-action
       */
      "touch-pz": ["touch-pinch-zoom"],
      /**
       * User Select
       * @see https://tailwindcss.com/docs/user-select
       */
      select: [{
        select: ["none", "text", "all", "auto"]
      }],
      /**
       * Will Change
       * @see https://tailwindcss.com/docs/will-change
       */
      "will-change": [{
        "will-change": ["auto", "scroll", "contents", "transform", me, de]
      }],
      // -----------
      // --- SVG ---
      // -----------
      /**
       * Fill
       * @see https://tailwindcss.com/docs/fill
       */
      fill: [{
        fill: ["none", ...Y()]
      }],
      /**
       * Stroke Width
       * @see https://tailwindcss.com/docs/stroke-width
       */
      "stroke-w": [{
        stroke: [_e, Lr, Ta, gy]
      }],
      /**
       * Stroke
       * @see https://tailwindcss.com/docs/stroke
       */
      stroke: [{
        stroke: ["none", ...Y()]
      }],
      // ---------------------
      // --- Accessibility ---
      // ---------------------
      /**
       * Forced Color Adjust
       * @see https://tailwindcss.com/docs/forced-color-adjust
       */
      "forced-color-adjust": [{
        "forced-color-adjust": ["auto", "none"]
      }]
    },
    conflictingClassGroups: {
      "container-named": ["container-type"],
      overflow: ["overflow-x", "overflow-y"],
      overscroll: ["overscroll-x", "overscroll-y"],
      inset: ["inset-x", "inset-y", "inset-bs", "inset-be", "start", "end", "top", "right", "bottom", "left"],
      "inset-x": ["start", "end", "right", "left"],
      "inset-y": ["inset-bs", "inset-be", "top", "bottom"],
      flex: ["basis", "grow", "shrink"],
      gap: ["gap-x", "gap-y"],
      p: ["px", "py", "ps", "pe", "pbs", "pbe", "pt", "pr", "pb", "pl"],
      px: ["ps", "pe", "pr", "pl"],
      py: ["pbs", "pbe", "pt", "pb"],
      m: ["mx", "my", "ms", "me", "mbs", "mbe", "mt", "mr", "mb", "ml"],
      mx: ["ms", "me", "mr", "ml"],
      my: ["mbs", "mbe", "mt", "mb"],
      size: ["w", "h"],
      "font-size": ["leading"],
      "fvn-normal": ["fvn-ordinal", "fvn-slashed-zero", "fvn-figure", "fvn-spacing", "fvn-fraction"],
      "fvn-ordinal": ["fvn-normal"],
      "fvn-slashed-zero": ["fvn-normal"],
      "fvn-figure": ["fvn-normal"],
      "fvn-spacing": ["fvn-normal"],
      "fvn-fraction": ["fvn-normal"],
      "line-clamp": ["display", "overflow"],
      rounded: ["rounded-s", "rounded-e", "rounded-t", "rounded-r", "rounded-b", "rounded-l", "rounded-ss", "rounded-se", "rounded-ee", "rounded-es", "rounded-tl", "rounded-tr", "rounded-br", "rounded-bl"],
      "rounded-s": ["rounded-ss", "rounded-es"],
      "rounded-e": ["rounded-se", "rounded-ee"],
      "rounded-t": ["rounded-tl", "rounded-tr"],
      "rounded-r": ["rounded-tr", "rounded-br"],
      "rounded-b": ["rounded-br", "rounded-bl"],
      "rounded-l": ["rounded-tl", "rounded-bl"],
      "border-spacing": ["border-spacing-x", "border-spacing-y"],
      "border-w": ["border-w-x", "border-w-y", "border-w-s", "border-w-e", "border-w-bs", "border-w-be", "border-w-t", "border-w-r", "border-w-b", "border-w-l"],
      "border-w-x": ["border-w-s", "border-w-e", "border-w-r", "border-w-l"],
      "border-w-y": ["border-w-bs", "border-w-be", "border-w-t", "border-w-b"],
      "border-color": ["border-color-x", "border-color-y", "border-color-s", "border-color-e", "border-color-bs", "border-color-be", "border-color-t", "border-color-r", "border-color-b", "border-color-l"],
      "border-color-x": ["border-color-s", "border-color-e", "border-color-r", "border-color-l"],
      "border-color-y": ["border-color-bs", "border-color-be", "border-color-t", "border-color-b"],
      translate: ["translate-x", "translate-y", "translate-none"],
      "translate-none": ["translate", "translate-x", "translate-y", "translate-z"],
      "scroll-m": ["scroll-mx", "scroll-my", "scroll-ms", "scroll-me", "scroll-mbs", "scroll-mbe", "scroll-mt", "scroll-mr", "scroll-mb", "scroll-ml"],
      "scroll-mx": ["scroll-ms", "scroll-me", "scroll-mr", "scroll-ml"],
      "scroll-my": ["scroll-mbs", "scroll-mbe", "scroll-mt", "scroll-mb"],
      "scroll-p": ["scroll-px", "scroll-py", "scroll-ps", "scroll-pe", "scroll-pbs", "scroll-pbe", "scroll-pt", "scroll-pr", "scroll-pb", "scroll-pl"],
      "scroll-px": ["scroll-ps", "scroll-pe", "scroll-pr", "scroll-pl"],
      "scroll-py": ["scroll-pbs", "scroll-pbe", "scroll-pt", "scroll-pb"],
      touch: ["touch-x", "touch-y", "touch-pz"],
      "touch-x": ["touch"],
      "touch-y": ["touch"],
      "touch-pz": ["touch"]
    },
    conflictingClassGroupModifiers: {
      "font-size": ["leading"]
    },
    postfixLookupClassGroups: ["container-type"],
    orderSensitiveModifiers: ["*", "**", "after", "backdrop", "before", "details-content", "file", "first-letter", "first-line", "marker", "placeholder", "selection"]
  };
}, Iw = /* @__PURE__ */ bw(Gw);
var Vw = Object.defineProperty, Lo = (a, o) => Vw(a, "name", { value: o, configurable: !0 }), Ob = !!(typeof window < "u" && window.document && window.document.createElement);
function Pe(a, o, { checkForDefaultPrevented: i = !0 } = {}) {
  return /* @__PURE__ */ Lo(function(s) {
    if (a?.(s), i === !1 || !s || !s.defaultPrevented)
      return o?.(s);
  }, "handleEvent");
}
Lo(Pe, "composeEventHandlers");
function Yw(a) {
  if (!Ob)
    throw new Error("Cannot access window outside of the DOM");
  return a?.ownerDocument?.defaultView ?? window;
}
Lo(Yw, "getOwnerWindow");
function xd(a) {
  if (!Ob)
    throw new Error("Cannot access document outside of the DOM");
  return a?.ownerDocument ?? document;
}
Lo(xd, "getOwnerDocument");
function Rb(a, o = !1) {
  const { activeElement: i } = xd(a);
  if (!i?.nodeName)
    return null;
  if (Ab(i) && i.contentDocument)
    return Rb(i.contentDocument.body, o);
  if (o) {
    const c = i.getAttribute("aria-activedescendant");
    if (c) {
      const s = xd(i).getElementById(c);
      if (s)
        return s;
    }
  }
  return i;
}
Lo(Rb, "getActiveElement");
function Ab(a) {
  return a.tagName === "IFRAME";
}
Lo(Ab, "isFrame");
var qw = Object.defineProperty, Qd = (a, o) => qw(a, "name", { value: o, configurable: !0 });
function wd(a, o) {
  if (typeof a == "function")
    return a(o);
  a != null && (a.current = o);
}
Qd(wd, "setRef");
function Nb(...a) {
  return (o) => {
    let i = !1;
    const c = a.map((s) => {
      const d = wd(s, o);
      return !i && typeof d == "function" && (i = !0), d;
    });
    if (i)
      return () => {
        for (let s = 0; s < c.length; s++) {
          const d = c[s];
          typeof d == "function" ? d() : wd(a[s], null);
        }
      };
  };
}
Qd(Nb, "composeRefs");
function Ze(...a) {
  return f.useCallback(Nb(...a), a);
}
Qd(Ze, "useComposedRefs");
var cd = { exports: {} }, Hr = {};
var Sy;
function Xw() {
  if (Sy) return Hr;
  Sy = 1;
  var a = /* @__PURE__ */ Symbol.for("react.transitional.element"), o = /* @__PURE__ */ Symbol.for("react.fragment");
  function i(c, s, d) {
    var m = null;
    if (d !== void 0 && (m = "" + d), s.key !== void 0 && (m = "" + s.key), "key" in s) {
      d = {};
      for (var v in s)
        v !== "key" && (d[v] = s[v]);
    } else d = s;
    return s = d.ref, {
      $$typeof: a,
      type: c,
      key: m,
      ref: s !== void 0 ? s : null,
      props: d
    };
  }
  return Hr.Fragment = o, Hr.jsx = i, Hr.jsxs = i, Hr;
}
var Ey;
function Kw() {
  return Ey || (Ey = 1, cd.exports = Xw()), cd.exports;
}
var U = Kw(), Qw = Object.defineProperty, fn = (a, o) => Qw(a, "name", { value: o, configurable: !0 });
// @__NO_SIDE_EFFECTS__
function Zw(a, o) {
  const i = f.createContext(o);
  i.displayName = a + "Context";
  const c = /* @__PURE__ */ fn((d) => {
    const { children: m, ...v } = d, y = f.useMemo(() => v, Object.values(v));
    return /* @__PURE__ */ U.jsx(i.Provider, { value: y, children: m });
  }, "Provider");
  c.displayName = a + "Provider";
  function s(d, m = {}) {
    const { optional: v = !1 } = m, y = f.useContext(i);
    if (y) return y;
    if (o !== void 0) return o;
    if (!v)
      throw new Error(`\`${d}\` must be used within \`${a}\``);
  }
  return fn(s, "useContext"), [c, s];
}
fn(Zw, "createContext");
// @__NO_SIDE_EFFECTS__
function Jl(a, o = []) {
  let i = [];
  function c(d, m) {
    const v = f.createContext(m);
    v.displayName = d + "Context";
    const y = i.length;
    i = [...i, m];
    const g = /* @__PURE__ */ fn((h) => {
      const { scope: E, children: x, ...T } = h, w = E?.[a]?.[y] || v, C = f.useMemo(() => T, Object.values(T));
      return /* @__PURE__ */ U.jsx(w.Provider, { value: C, children: x });
    }, "Provider");
    g.displayName = d + "Provider";
    function b(h, E, x = {}) {
      const { optional: T = !1 } = x, w = E?.[a]?.[y] || v, C = f.useContext(w);
      if (C) return C;
      if (m !== void 0) return m;
      if (!T)
        throw new Error(`\`${h}\` must be used within \`${d}\``);
    }
    return fn(b, "useContext"), [g, b];
  }
  fn(c, "createContext");
  const s = /* @__PURE__ */ fn(() => {
    const d = i.map((m) => f.createContext(m));
    return /* @__PURE__ */ fn(function(v) {
      const y = v?.[a] || d;
      return f.useMemo(
        () => ({ [`__scope${a}`]: { ...v, [a]: y } }),
        [v, y]
      );
    }, "useScope");
  }, "createScope");
  return s.scopeName = a, [c, Mb(s, ...o)];
}
fn(Jl, "createContextScope");
function Mb(...a) {
  const o = a[0];
  if (a.length === 1) return o;
  const i = /* @__PURE__ */ fn(() => {
    const c = a.map((s) => ({
      useScope: s(),
      scopeName: s.scopeName
    }));
    return /* @__PURE__ */ fn(function(d) {
      const m = c.reduce((v, { useScope: y, scopeName: g }) => {
        const h = y(d)[`__scope${g}`];
        return { ...v, ...h };
      }, {});
      return f.useMemo(() => ({ [`__scope${o.scopeName}`]: m }), [m]);
    }, "useComposedScopes");
  }, "createScope");
  return i.scopeName = o.scopeName, i;
}
fn(Mb, "composeContextScopes");
var ct = globalThis?.document ? f.useLayoutEffect : () => {
}, Fw = Object.defineProperty, $w = (a, o) => Fw(a, "name", { value: o, configurable: !0 }), Cy = Fl[" useEffectEvent ".trim().toString()], xy = Fl[" useInsertionEffect ".trim().toString()];
function Db(a) {
  if (typeof Cy == "function")
    return Cy(a);
  const o = f.useRef(() => {
    throw new Error("Cannot call an event handler while rendering.");
  });
  return typeof xy == "function" ? xy(() => {
    o.current = a;
  }) : ct(() => {
    o.current = a;
  }), f.useMemo(() => ((...i) => o.current?.(...i)), []);
}
$w(Db, "useEffectEvent");
var Jw = Object.defineProperty, Xr = (a, o) => Jw(a, "name", { value: o, configurable: !0 }), Ww = Fl[" useInsertionEffect ".trim().toString()] || ct;
function Uo({
  prop: a,
  defaultProp: o,
  onChange: i = /* @__PURE__ */ Xr(() => {
  }, "onChange"),
  caller: c
}) {
  const [s, d, m] = zb({
    defaultProp: o,
    onChange: i
  }), v = a !== void 0, y = v ? a : s, g = f.useCallback(
    (b) => {
      if (v) {
        const h = Ub(b) ? b(a) : b;
        h !== a && m.current?.(h);
      } else
        d(b);
    },
    [v, a, d, m]
  );
  return [y, g];
}
Xr(Uo, "useControllableState");
function zb({
  defaultProp: a,
  onChange: o
}) {
  const [i, c] = f.useState(a), s = f.useRef(i), d = f.useRef(o);
  return Ww(() => {
    d.current = o;
  }, [o]), f.useEffect(() => {
    s.current !== i && (d.current?.(i), s.current = i);
  }, [i, s]), [i, c, d];
}
Xr(zb, "useUncontrolledState");
function Ub(a) {
  return typeof a == "function";
}
Xr(Ub, "isFunction");
var wy = /* @__PURE__ */ Symbol("RADIX:SYNC_STATE");
function eT(a, o, i, c) {
  const { prop: s, defaultProp: d, onChange: m, caller: v } = o, y = s !== void 0, g = Db(m), b = [{ ...i, state: d }];
  c && b.push(c);
  const [h, E] = f.useReducer(
    (C, _) => {
      if (_.type === wy)
        return { ...C, state: _.state };
      const A = a(C, _);
      return y && !Object.is(A.state, C.state) && g(A.state), A;
    },
    ...b
  ), x = h.state, T = f.useRef(x);
  f.useEffect(() => {
    T.current !== x && (T.current = x, y || g(x));
  }, [x, T, y]);
  const w = f.useMemo(() => s !== void 0 ? { ...h, state: s } : h, [h, s]);
  return f.useEffect(() => {
    y && !Object.is(s, h.state) && E({ type: wy, state: s });
  }, [s, h.state, y]), [w, E];
}
Xr(eT, "useControllableStateReducer");
var tT = Object.defineProperty, nT = (a, o) => tT(a, "name", { value: o, configurable: !0 });
function Zd(a) {
  const [o, i] = f.useState(void 0);
  return ct(() => {
    if (a) {
      i({ width: a.offsetWidth, height: a.offsetHeight });
      let c = 0;
      const s = new ResizeObserver((d) => {
        if (!Array.isArray(d) || !d.length)
          return;
        const m = d[0];
        window.cancelAnimationFrame(c), c = window.requestAnimationFrame(() => {
          let v, y;
          if ("borderBoxSize" in m) {
            const g = m.borderBoxSize, b = Array.isArray(g) ? g[0] : g;
            v = b.inlineSize, y = b.blockSize;
          } else
            v = a.offsetWidth, y = a.offsetHeight;
          i({ width: v, height: y });
        });
      });
      return s.observe(a, { box: "border-box" }), () => {
        window.cancelAnimationFrame(c), s.unobserve(a);
      };
    } else
      i(void 0);
  }, [a]), o;
}
nT(Zd, "useSize");
var Da = sb();
const lT = /* @__PURE__ */ ub(Da);
var aT = Object.defineProperty, Wt = (a, o) => aT(a, "name", { value: o, configurable: !0 });
// @__NO_SIDE_EFFECTS__
function Yl(a) {
  const o = f.forwardRef((i, c) => {
    let { children: s, ...d } = i, m = null, v = !1;
    const y = [];
    s = Gb(s), f.Children.forEach(s, (E) => {
      if (kb(E)) {
        v = !0;
        const x = E;
        let T = "child" in x.props ? x.props.child : x.props.children;
        for (; Fd(T) && typeof Zc == "function"; )
          T = Zc(T._payload);
        m = oT(x, T), y.push(m?.props?.children);
      } else
        y.push(E);
    }), m ? m = f.cloneElement(m, void 0, y) : (
      // A `Slottable` was found but it didn't resolve to a single element (e.g.
      // it wrapped multiple elements, text, or a render-prop `child` that
      // wasn't an element). Don't fall back to treating the `Slottable` wrapper
      // itself as the slot target — throw a descriptive error below instead.
      !v && f.Children.count(s) === 1 && f.isValidElement(s) && (m = s)
    );
    const g = m ? Bb(m) : void 0, b = Ze(c, g);
    if (!m) {
      if (s || s === 0)
        throw new Error(
          v ? cT(a) : iT(a)
        );
      return s;
    }
    const h = Hb(d, m.props ?? {});
    return m.type !== f.Fragment && (h.ref = c ? b : g), f.cloneElement(m, h);
  });
  return o.displayName = `${a}.Slot`, o;
}
Wt(Yl, "createSlot");
var jb = /* @__PURE__ */ Symbol.for("radix.slottable");
// @__NO_SIDE_EFFECTS__
function Lb(a) {
  const o = /* @__PURE__ */ Wt((i) => "child" in i ? i.children(i.child) : i.children, "Slottable");
  return o.displayName = `${a}.Slottable`, o.__radixId = jb, o;
}
Wt(Lb, "createSlottable");
var oT = /* @__PURE__ */ Wt((a, o) => "child" in a.props ? f.isValidElement(o) ? f.cloneElement(o, void 0, a.props.children(o.props.children)) : null : f.isValidElement(o) ? o : null, "getSlottableElementFromSlottable");
function Hb(a, o) {
  const i = { ...o };
  for (const c in o) {
    const s = a[c], d = o[c];
    /^on[A-Z]/.test(c) ? s && d ? i[c] = (...v) => {
      const y = d(...v);
      return s(...v), y;
    } : s && (i[c] = s) : c === "style" ? i[c] = { ...s, ...d } : c === "className" ? i[c] = [s, d].filter(Boolean).join(" ") : c === "aria-describedby" && (i[c] = Ib(d, s));
  }
  return { ...a, ...i };
}
Wt(Hb, "mergeProps");
function Bb(a) {
  let o = Object.getOwnPropertyDescriptor(a.props, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning;
  return i ? a.ref : (o = Object.getOwnPropertyDescriptor(a, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning, i ? a.props.ref : a.props.ref || a.ref);
}
Wt(Bb, "getElementRef");
function kb(a) {
  return f.isValidElement(a) && typeof a.type == "function" && "__radixId" in a.type && a.type.__radixId === jb;
}
Wt(kb, "isSlottable");
var rT = /* @__PURE__ */ Symbol.for("react.lazy");
function Fd(a) {
  return a != null && typeof a == "object" && "$$typeof" in a && a.$$typeof === rT && "_payload" in a && Pb(a._payload);
}
Wt(Fd, "isLazyComponent");
function Pb(a) {
  return typeof a == "object" && a !== null && "then" in a;
}
Wt(Pb, "isPromiseLike");
function Gb(a) {
  let o = a;
  for (; Fd(o) && typeof Zc == "function"; )
    o = Zc(o._payload);
  return o;
}
Wt(Gb, "useUnwrappedLazy");
function Ib(...a) {
  const o = /* @__PURE__ */ new Set();
  for (const i of a)
    if (typeof i == "string")
      for (const c of String(i).trim().split(/\s+/))
        c && o.add(c);
  return o.size > 0 ? Array.from(o).join(" ") : void 0;
}
Wt(Ib, "concatAriaDescribedby");
var iT = /* @__PURE__ */ Wt((a) => `${a} failed to slot onto its children. Expected a single React element child or \`Slottable\`.`, "createSlotError"), cT = /* @__PURE__ */ Wt((a) => `${a} failed to slot onto its \`Slottable\`. Expected \`Slottable\` to receive a single React element child.`, "createSlottableError"), Zc = Fl[" use ".trim().toString()], uT = Object.defineProperty, sT = (a, o) => uT(a, "name", { value: o, configurable: !0 }), fT = [
  "a",
  "button",
  "div",
  "form",
  "h2",
  "h3",
  "img",
  "input",
  "label",
  "li",
  "nav",
  "ol",
  "p",
  "select",
  "span",
  "svg",
  "ul"
], Je = fT.reduce((a, o) => {
  const i = /* @__PURE__ */ Yl(`Primitive.${o}`), c = f.forwardRef((s, d) => {
    const { asChild: m, ...v } = s, y = m ? i : o;
    return typeof window < "u" && (window[/* @__PURE__ */ Symbol.for("radix-ui")] = !0), /* @__PURE__ */ U.jsx(y, { ...v, ref: d });
  });
  return c.displayName = `Primitive.${o}`, { ...a, [o]: c };
}, {});
function Vb(a, o) {
  a && Da.flushSync(() => a.dispatchEvent(o));
}
sT(Vb, "dispatchDiscreteCustomEvent");
var dT = Object.defineProperty, ql = (a, o) => dT(a, "name", { value: o, configurable: !0 }), $d = "Switch", [mT, FM] = /* @__PURE__ */ Jl($d), [vT, Jd] = mT($d);
function Yb(a) {
  const {
    __scopeSwitch: o,
    checked: i,
    children: c,
    defaultChecked: s,
    disabled: d,
    form: m,
    name: v,
    onCheckedChange: y,
    required: g,
    value: b = "on",
    // @ts-expect-error
    internal_do_not_use_render: h
  } = a, [E, x] = Uo({
    prop: i,
    defaultProp: s ?? !1,
    onChange: y,
    caller: $d
  }), [T, w] = f.useState(null), [C, _] = f.useState(null), [A, R] = f.useState(null), N = T ? !!m || !!T.closest("form") : (
    // We set this to true by default so that events bubble to forms without JS (SSR)
    !0
  ), q = {
    checked: E,
    setChecked: x,
    disabled: d,
    control: T,
    setControl: w,
    name: v,
    form: m,
    value: b,
    userClick: A,
    onUserClick: R,
    required: g,
    defaultChecked: s,
    isFormControl: N,
    bubbleInput: C,
    setBubbleInput: _
  };
  return /* @__PURE__ */ U.jsx(vT, { scope: o, ...q, children: qb(h) ? h(q) : c });
}
ql(Yb, "SwitchProvider");
var pT = "SwitchTrigger", hT = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ ql(function({ __scopeSwitch: o, onClick: i, ...c }, s) {
    const {
      control: d,
      form: m,
      value: v,
      disabled: y,
      checked: g,
      required: b,
      setControl: h,
      setChecked: E,
      onUserClick: x,
      isFormControl: T,
      bubbleInput: w
    } = Jd(pT, o), C = Ze(s, h), _ = f.useRef(g);
    return f.useEffect(() => {
      const A = m ? d?.ownerDocument.getElementById(m) : d?.form;
      if (A instanceof HTMLFormElement) {
        const R = /* @__PURE__ */ ql(() => E(_.current), "reset");
        return A.addEventListener("reset", R), () => A.removeEventListener("reset", R);
      }
    }, [d, m, E]), /* @__PURE__ */ U.jsx(
      Je.button,
      {
        type: "button",
        role: "switch",
        "aria-checked": g,
        "aria-required": b,
        "data-state": Wd(g),
        "data-disabled": y ? "" : void 0,
        disabled: y,
        value: v,
        ...c,
        ref: C,
        onClick: Pe(i, (A) => {
          const R = A.isPropagationStopped();
          x({ requestedChecked: !g, hasConsumerStoppedPropagation: R }), E((N) => !N), w && T && (R || A.stopPropagation());
        })
      }
    );
  }, "SwitchTrigger")
), gT = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ ql(function(o, i) {
    const {
      __scopeSwitch: c,
      name: s,
      checked: d,
      defaultChecked: m,
      required: v,
      disabled: y,
      value: g,
      onCheckedChange: b,
      form: h,
      ...E
    } = o;
    return /* @__PURE__ */ U.jsx(
      Yb,
      {
        __scopeSwitch: c,
        checked: d,
        defaultChecked: m,
        disabled: y,
        required: v,
        onCheckedChange: b,
        name: s,
        form: h,
        value: g,
        internal_do_not_use_render: ({ isFormControl: x }) => /* @__PURE__ */ U.jsxs(U.Fragment, { children: [
          /* @__PURE__ */ U.jsx(
            hT,
            {
              ...E,
              ref: i,
              __scopeSwitch: c
            }
          ),
          x && /* @__PURE__ */ U.jsx(
            ET,
            {
              __scopeSwitch: c
            }
          )
        ] })
      }
    );
  }, "Switch")
), yT = "SwitchThumb", bT = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ ql(function(o, i) {
    const { __scopeSwitch: c, ...s } = o, d = Jd(yT, c);
    return /* @__PURE__ */ U.jsx(
      Je.span,
      {
        "data-state": Wd(d.checked),
        "data-disabled": d.disabled ? "" : void 0,
        ...s,
        ref: i
      }
    );
  }, "SwitchThumb")
), ST = "SwitchBubbleInput", ET = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ ql(function({ __scopeSwitch: o, onClick: i, ...c }, s) {
    const {
      control: d,
      userClick: m,
      checked: v,
      defaultChecked: y,
      required: g,
      disabled: b,
      name: h,
      value: E,
      form: x,
      bubbleInput: T,
      setBubbleInput: w
    } = Jd(ST, o), C = Ze(s, w), _ = Zd(d), A = f.useRef(!1), R = f.useRef(v), N = f.useRef(m), q = f.useRef(null);
    f.useEffect(() => {
      const B = T;
      if (!B) return;
      const z = window.HTMLInputElement.prototype, le = Object.getOwnPropertyDescriptor(
        z,
        "checked"
      ).set;
      if (!le)
        return;
      const J = R.current !== v;
      R.current = v;
      const W = m !== null && m !== N.current;
      if (N.current = m, W)
        q.current = J ? null : m, J && le.call(B, v), B.dispatchEvent(
          new Event("click", { bubbles: !m.hasConsumerStoppedPropagation })
        );
      else if (J) {
        const oe = q.current;
        q.current = null;
        const re = oe?.requestedChecked === v;
        A.current = !0, le.call(B, v), B.dispatchEvent(
          new Event("click", {
            bubbles: !(re && oe.hasConsumerStoppedPropagation)
          })
        ), A.current = !1;
      }
    }, [T, v, m]);
    const P = f.useRef(v);
    return /* @__PURE__ */ U.jsx(
      Je.input,
      {
        type: "checkbox",
        "aria-hidden": !0,
        defaultChecked: y ?? P.current,
        required: g,
        disabled: b,
        name: h,
        value: E,
        form: x,
        ...c,
        tabIndex: -1,
        ref: C,
        onClick: Pe(i, (B) => {
          A.current && B.stopPropagation();
        }),
        style: {
          ...c.style,
          ..._,
          position: "absolute",
          pointerEvents: "none",
          opacity: 0,
          margin: 0,
          // We transform because the input is absolutely positioned but we have
          // rendered it **after** the button. This pulls it back to sit on top
          // of the button.
          transform: "translateX(-100%)"
        }
      }
    );
  }, "SwitchBubbleInput")
);
function qb(a) {
  return typeof a == "function";
}
ql(qb, "isFunction");
function Wd(a) {
  return a ? "checked" : "unchecked";
}
ql(Wd, "getState");
var CT = Object.defineProperty, xT = (a, o) => CT(a, "name", { value: o, configurable: !0 });
function Td(a, [o, i]) {
  return Math.min(i, Math.max(o, a));
}
xT(Td, "clamp");
var wT = Object.defineProperty, ft = (a, o) => wT(a, "name", { value: o, configurable: !0 });
// @__NO_SIDE_EFFECTS__
function Xb(a) {
  const o = a + "CollectionProvider", [i, c] = /* @__PURE__ */ Jl(o), [s, d] = i(
    o,
    { collectionRef: { current: null }, itemMap: /* @__PURE__ */ new Map() }
  ), m = /* @__PURE__ */ ft((w) => {
    const { scope: C, children: _ } = w, A = f.useRef(null), R = f.useRef(/* @__PURE__ */ new Map()).current;
    return /* @__PURE__ */ U.jsx(s, { scope: C, itemMap: R, collectionRef: A, children: _ });
  }, "CollectionProvider");
  m.displayName = o;
  const v = a + "CollectionSlot", y = /* @__PURE__ */ Yl(v), g = f.forwardRef(
    (w, C) => {
      const { scope: _, children: A } = w, R = d(v, _), N = Ze(C, R.collectionRef);
      return /* @__PURE__ */ U.jsx(y, { ref: N, children: A });
    }
  );
  g.displayName = v;
  const b = a + "CollectionItemSlot", h = "data-radix-collection-item", E = /* @__PURE__ */ Yl(b), x = f.forwardRef(
    (w, C) => {
      const { scope: _, children: A, ...R } = w, N = f.useRef(null), q = Ze(C, N), P = d(b, _);
      return f.useEffect(() => (P.itemMap.set(N, { ref: N, ...R }), () => {
        P.itemMap.delete(N);
      })), /* @__PURE__ */ U.jsx(E, { [h]: "", ref: q, children: A });
    }
  );
  x.displayName = b;
  function T(w) {
    const C = d(a + "CollectionConsumer", w);
    return f.useCallback(() => {
      const A = C.collectionRef.current;
      if (!A) return [];
      const R = Array.from(A.querySelectorAll(`[${h}]`));
      return Array.from(C.itemMap.values()).sort(
        (P, B) => R.indexOf(P.ref.current) - R.indexOf(B.ref.current)
      );
    }, [C.collectionRef, C.itemMap]);
  }
  return ft(T, "useCollection"), [
    { Provider: m, Slot: g, ItemSlot: x },
    T,
    c
  ];
}
ft(Xb, "createCollection");
var Ty = /* @__PURE__ */ new WeakMap(), zc = class Gl extends Map {
  static {
    ft(this, "OrderedDict");
  }
  #e;
  constructor(o) {
    super(o), this.#e = [...super.keys()], Ty.set(this, !0);
  }
  set(o, i) {
    return Ty.get(this) && !this.has(o) && this.#e.push(o), super.set(o, i), this;
  }
  /**
   * Sets a key-value pair so that it ends up at the given index.
   * - Existing keys are moved
   * - Negative indices count from the end of the resulting dictionary, so
   *   inserting at -1 makes the item the last one, -2 the second to last, etc.
   * - Out-of-range indices are clamped
   */
  insert(o, i, c) {
    const s = this.has(i), d = s ? this.size : this.size + 1, m = em(o), v = m >= 0 ? Math.min(m, d - 1) : Math.max(d + m, 0);
    if (s ? this.#e.indexOf(i) === v : v === this.size)
      return this.set(i, c), this;
    const y = this.#e.filter((b) => b !== i);
    y.splice(v, 0, i);
    const g = y.map((b) => [
      b,
      b === i ? c : this.get(b)
    ]);
    this.clear();
    for (const [b, h] of g)
      this.set(b, h);
    return this;
  }
  with(o, i, c) {
    const s = new Gl(this);
    return s.insert(o, i, c), s;
  }
  before(o) {
    const i = this.#e.indexOf(o) - 1;
    if (!(i < 0))
      return this.entryAt(i);
  }
  /**
   * Sets a new key-value pair at the position before the given key.
   */
  setBefore(o, i, c) {
    const s = this.#e.indexOf(o);
    if (s === -1)
      return this;
    const d = this.#e.indexOf(i), m = d !== -1 && d < s ? s - 1 : s;
    return this.insert(m, i, c);
  }
  after(o) {
    let i = this.#e.indexOf(o);
    if (i = i === -1 || i === this.size - 1 ? -1 : i + 1, i !== -1)
      return this.entryAt(i);
  }
  /**
   * Sets a new key-value pair at the position after the given key.
   */
  setAfter(o, i, c) {
    const s = this.#e.indexOf(o);
    if (s === -1)
      return this;
    const d = this.#e.indexOf(i), m = d !== -1 && d <= s ? s : s + 1;
    return this.insert(m, i, c);
  }
  first() {
    return this.entryAt(0);
  }
  last() {
    return this.entryAt(-1);
  }
  clear() {
    return this.#e = [], super.clear();
  }
  delete(o) {
    const i = super.delete(o);
    return i && this.#e.splice(this.#e.indexOf(o), 1), i;
  }
  deleteAt(o) {
    const i = this.keyAt(o);
    return i !== void 0 ? this.delete(i) : !1;
  }
  at(o) {
    const i = Ic(this.#e, o);
    if (i !== void 0)
      return this.get(i);
  }
  entryAt(o) {
    const i = Ic(this.#e, o);
    if (i !== void 0)
      return [i, this.get(i)];
  }
  indexOf(o) {
    return this.#e.indexOf(o);
  }
  keyAt(o) {
    return Ic(this.#e, o);
  }
  from(o, i) {
    const c = this.indexOf(o);
    if (c === -1)
      return;
    let s = c + i;
    return s < 0 && (s = 0), s >= this.size && (s = this.size - 1), this.at(s);
  }
  keyFrom(o, i) {
    const c = this.indexOf(o);
    if (c === -1)
      return;
    let s = c + i;
    return s < 0 && (s = 0), s >= this.size && (s = this.size - 1), this.keyAt(s);
  }
  find(o, i) {
    let c = 0;
    for (const s of this) {
      if (Reflect.apply(o, i, [s, c, this]))
        return s;
      c++;
    }
  }
  findIndex(o, i) {
    let c = 0;
    for (const s of this) {
      if (Reflect.apply(o, i, [s, c, this]))
        return c;
      c++;
    }
    return -1;
  }
  filter(o, i) {
    const c = [];
    let s = 0;
    for (const d of this)
      Reflect.apply(o, i, [d, s, this]) && c.push(d), s++;
    return new Gl(c);
  }
  map(o, i) {
    const c = [];
    let s = 0;
    for (const d of this)
      c.push([d[0], Reflect.apply(o, i, [d, s, this])]), s++;
    return new Gl(c);
  }
  reduce(...o) {
    const [i, c] = o, s = o.length > 1;
    if (!s && this.size === 0)
      throw new TypeError("Reduce of empty OrderedDict with no initial value");
    let d = 0, m = c;
    for (const v of this)
      d === 0 && !s ? m = v : m = Reflect.apply(i, this, [m, v, d, this]), d++;
    return m;
  }
  reduceRight(...o) {
    const [i, c] = o, s = o.length > 1;
    if (!s && this.size === 0)
      throw new TypeError("Reduce of empty OrderedDict with no initial value");
    let d = c;
    for (let m = this.size - 1; m >= 0; m--) {
      const v = this.entryAt(m);
      m === this.size - 1 && !s ? d = v : d = Reflect.apply(i, this, [d, v, m, this]);
    }
    return d;
  }
  /**
   * Sorts the dictionary in place. This method mutates the dictionary and
   * returns a reference to the same object
   *
   * @param compareFn Function used to determine the order of the elements. It
   * is expected to return a negative value if the first argument is less than
   * the second argument, zero if they're equal, and a positive value otherwise.
   */
  sort(o) {
    if (typeof o != "function")
      throw new TypeError("OrderedDict.sort requires a compare function");
    const i = [...this.entries()].sort(o);
    this.clear();
    for (const [c, s] of i)
      this.set(c, s);
    return this;
  }
  /**
   * Returns a copy of the dictionary with its elements sorted.
   *
   * @param compareFn Function used to determine the order of the elements. It
   * is expected to return a negative value if the first argument is less than
   * the second argument, zero if they're equal, and a positive value otherwise.
   */
  toSorted(o) {
    if (typeof o != "function")
      throw new TypeError("OrderedDict.toSorted requires a compare function");
    const i = [...this.entries()].sort(o);
    return new Gl(i);
  }
  toReversed() {
    const o = new Gl();
    for (let i = this.size - 1; i >= 0; i--) {
      const c = this.keyAt(i), s = this.get(c);
      o.set(c, s);
    }
    return o;
  }
  toSpliced(...o) {
    const i = [...this.entries()];
    return i.splice(...o), new Gl(i);
  }
  slice(o, i) {
    const c = new Gl();
    for (const s of this.#e.slice(o, i))
      c.set(s, this.get(s));
    return c;
  }
  every(o, i) {
    let c = 0;
    for (const s of this) {
      if (!Reflect.apply(o, i, [s, c, this]))
        return !1;
      c++;
    }
    return !0;
  }
  some(o, i) {
    let c = 0;
    for (const s of this) {
      if (Reflect.apply(o, i, [s, c, this]))
        return !0;
      c++;
    }
    return !1;
  }
};
function Ic(a, o) {
  if ("at" in Array.prototype)
    return Array.prototype.at.call(a, o);
  const i = Kb(a, o);
  return i === -1 ? void 0 : a[i];
}
ft(Ic, "at");
function Kb(a, o) {
  const i = a.length, c = em(o), s = c >= 0 ? c : i + c;
  return s < 0 || s >= i ? -1 : s;
}
ft(Kb, "toSafeIndex");
function em(a) {
  return a !== a || a === 0 ? 0 : Math.trunc(a);
}
ft(em, "toSafeInteger");
// @__NO_SIDE_EFFECTS__
function TT(a) {
  const o = a + "CollectionProvider", [i, c] = /* @__PURE__ */ Jl(o), [s, d] = i(o);
  s.displayName = a + "CollectionStableContextProvider";
  const [m, v] = i(o);
  m.displayName = a + "CollectionStatefulContextProvider";
  const y = /* @__PURE__ */ ft(({ state: P, ...B }) => P ? /* @__PURE__ */ U.jsx(b, { ...B, state: P }) : /* @__PURE__ */ U.jsx(g, { ...B }), "CollectionProvider");
  y.displayName = o;
  const g = /* @__PURE__ */ ft((P) => {
    const B = A();
    return /* @__PURE__ */ U.jsx(b, { ...P, state: B });
  }, "CollectionInit");
  g.displayName = a + "CollectionInit";
  const b = /* @__PURE__ */ ft((P) => {
    const { scope: B, children: z, state: Z } = P, le = f.useRef(null), [J, W] = f.useState(
      null
    ), oe = Ze(le, W), [re, ae] = Z, L = f.useRef(
      new zc()
    ), ee = f.useCallback(() => {
      const F = L.current;
      return Fb(F) || F.sort(Vc), F;
    }, []);
    return f.useEffect(() => {
      if (!J)
        return;
      const F = $b(() => {
        ae(($) => {
          const Y = $.toSorted(Vc);
          return Y.some(([we], je) => $.keyAt(je) !== we) ? Y : $;
        });
      });
      return F.observe(J, {
        childList: !0,
        subtree: !0
      }), () => {
        F.disconnect();
      };
    }, [J, ae]), /* @__PURE__ */ U.jsx(
      s,
      {
        scope: B,
        collectionElementRef: oe,
        collectionElementRefObject: le,
        getCollection: ee,
        setCollection: ae,
        registryRef: L,
        children: /* @__PURE__ */ U.jsx(
          m,
          {
            scope: B,
            collectionElement: J,
            collection: re,
            children: z
          }
        )
      }
    );
  }, "CollectionProviderImpl");
  b.displayName = a + "CollectionProviderImpl";
  const h = a + "CollectionSlot", E = /* @__PURE__ */ Yl(h), x = f.forwardRef(
    (P, B) => {
      const { scope: z, children: Z } = P, le = d(h, z), J = Ze(B, le.collectionElementRef);
      return /* @__PURE__ */ U.jsx(E, { ref: J, children: Z });
    }
  );
  x.displayName = h;
  const T = a + "CollectionItemSlot", w = "data-radix-collection-item", C = /* @__PURE__ */ Yl(T), _ = f.forwardRef(
    (P, B) => {
      const { scope: z, children: Z, ...le } = P, J = f.useRef(null), W = d(T, z), { setCollection: oe, registryRef: re } = W, ae = f.useRef(le);
      Qb(ae.current, le) || (ae.current = le);
      const L = ae.current, ee = f.useCallback(
        (Y) => {
          const ge = re.current;
          Y ? ge.set(Y, {
            ...ae.current,
            element: Y
          }) : J.current && ge.delete(J.current);
        },
        [re]
      ), F = Ze(B, ee, J);
      ct(() => {
        const Y = J.current, ge = re.current;
        Y && ge.has(Y) && ge.set(Y, { ...L, element: Y });
      }, [L, re]);
      const $ = f.useRef(null);
      return f.useEffect(() => {
        const Y = J.current, ge = $.current;
        (ge?.element ?? null) === Y && (!Y || ge?.itemData === L) || ($.current = Y ? { element: Y, itemData: L } : null, oe((we) => {
          const je = new zc(we);
          return ge && ge.element !== Y && je.delete(ge.element), Y && je.set(Y, { ...L, element: Y }), je.sort(Vc);
        }));
      }), f.useEffect(() => () => {
        const Y = $.current;
        $.current = null, Y && oe((ge) => {
          if (!ge.has(Y.element))
            return ge;
          const we = new zc(ge);
          return we.delete(Y.element), we;
        });
      }, [oe]), /* @__PURE__ */ U.jsx(C, { [w]: "", ref: F, children: Z });
    }
  );
  _.displayName = T;
  function A() {
    return f.useState(new zc());
  }
  ft(A, "useInitCollection");
  function R(P) {
    const { collection: B } = v(a + "CollectionConsumer", P);
    return B;
  }
  ft(R, "useCollection");
  function N(P) {
    const { getCollection: B } = d(a + "CollectionConsumer", P);
    return B;
  }
  return ft(N, "useGetCollection"), [
    { Provider: y, Slot: x, ItemSlot: _ },
    {
      createCollectionScope: c,
      useCollection: R,
      useGetCollection: N,
      useInitCollection: A
    }
  ];
}
ft(TT, "createCollection");
function Qb(a, o) {
  if (a === o) return !0;
  if (typeof a != "object" || typeof o != "object" || a == null || o == null) return !1;
  const i = Object.keys(a), c = Object.keys(o);
  if (i.length !== c.length) return !1;
  for (const s of i)
    if (!Object.prototype.hasOwnProperty.call(o, s) || a[s] !== o[s]) return !1;
  return !0;
}
ft(Qb, "shallowEqual");
function Zb(a, o) {
  return !!(o.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_PRECEDING);
}
ft(Zb, "isElementPreceding");
function Fb(a) {
  let o;
  for (const i of a.keys()) {
    if (o) {
      const c = o.compareDocumentPosition(i);
      if (!(c & Node.DOCUMENT_POSITION_DISCONNECTED) && c & Node.DOCUMENT_POSITION_PRECEDING)
        return !1;
    }
    o = i;
  }
  return !0;
}
ft(Fb, "isInDocumentOrder");
function Vc(a, o) {
  return !a[1].element || !o[1].element ? 0 : Zb(a[1].element, o[1].element) ? -1 : 1;
}
ft(Vc, "sortByDocumentPosition");
function $b(a) {
  return new MutationObserver((i) => {
    for (const c of i)
      if (c.type === "childList") {
        a();
        return;
      }
  });
}
ft($b, "getChildListObserver");
var _T = Object.defineProperty, OT = (a, o) => _T(a, "name", { value: o, configurable: !0 }), RT = {
  LTR: "ltr"
}, AT = f.createContext(void 0);
function Jb(a) {
  const o = f.useContext(AT);
  return a || o || RT.LTR;
}
OT(Jb, "useDirection");
var NT = Object.defineProperty, MT = (a, o) => NT(a, "name", { value: o, configurable: !0 }), _y = Fl[" useInsertionEffect ".trim().toString()];
function Hn(a) {
  const o = f.useRef(a);
  return typeof _y == "function" ? _y(() => {
    o.current = a;
  }) : ct(() => {
    o.current = a;
  }), f.useMemo(() => ((...i) => o.current?.(...i)), []);
}
MT(Hn, "useCallbackRef");
var DT = Object.defineProperty, gt = (a, o) => DT(a, "name", { value: o, configurable: !0 }), _d = "dismissableLayer.update", zT = "dismissableLayer.pointerDownOutside", UT = "dismissableLayer.focusOutside", Oy, Wb = f.createContext({
  layers: /* @__PURE__ */ new Set(),
  layersWithOutsidePointerEventsDisabled: /* @__PURE__ */ new Set(),
  branches: /* @__PURE__ */ new Set(),
  // Outside elements that belong to a layer's own dismiss affordance (eg, a
  // dialog overlay). Pressing them should dismiss the layer regardless of
  // whether or not they stop propagation.
  //
  // See https://github.com/radix-ui/primitives/issues/3346
  dismissableSurfaces: /* @__PURE__ */ new Set()
}), tm = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ gt(function(o, i) {
    const {
      disableOutsidePointerEvents: c = !1,
      deferPointerDownOutside: s = !1,
      onEscapeKeyDown: d,
      onPointerDownOutside: m,
      onFocusOutside: v,
      onInteractOutside: y,
      onDismiss: g,
      ...b
    } = o, h = f.useContext(Wb), [E, x] = f.useState(null), T = E?.ownerDocument ?? globalThis?.document, [, w] = f.useState({}), C = Ze(i, x), _ = Array.from(h.layers), [A] = [
      ...h.layersWithOutsidePointerEventsDisabled
    ].slice(-1), R = A ? _.indexOf(A) : -1, N = E ? _.indexOf(E) : -1, q = h.layersWithOutsidePointerEventsDisabled.size > 0, P = N >= R, B = f.useRef(!1), z = t0(
      (W) => {
        m?.(W), y?.(W), W.defaultPrevented || g?.();
      },
      {
        ownerDocument: T,
        deferPointerDownOutside: s,
        isDeferredPointerDownOutsideRef: B,
        dismissableSurfaces: h.dismissableSurfaces,
        shouldHandlePointerDownOutside: f.useCallback(
          (W) => {
            if (!(W instanceof Node))
              return !1;
            const oe = [...h.branches].some(
              (re) => re.contains(W)
            );
            return P && !oe;
          },
          [h.branches, P]
        )
      }
    ), Z = n0((W) => {
      if (s && B.current)
        return;
      const oe = W.target;
      [...h.branches].some((ae) => ae.contains(oe)) || (v?.(W), y?.(W), W.defaultPrevented || g?.());
    }, T), le = E ? N === _.length - 1 : !1, J = Hn((W) => {
      W.key === "Escape" && (d?.(W), !W.defaultPrevented && g && (W.preventDefault(), g()));
    });
    return f.useEffect(() => {
      if (le)
        return T.addEventListener("keydown", J, { capture: !0 }), () => T.removeEventListener("keydown", J, { capture: !0 });
    }, [T, le, J]), f.useEffect(() => {
      if (E)
        return c && (h.layersWithOutsidePointerEventsDisabled.size === 0 && (Oy = T.body.style.pointerEvents, T.body.style.pointerEvents = "none"), h.layersWithOutsidePointerEventsDisabled.add(E)), h.layers.add(E), Od(), () => {
          c && (h.layersWithOutsidePointerEventsDisabled.delete(E), h.layersWithOutsidePointerEventsDisabled.size === 0 && (T.body.style.pointerEvents = Oy));
        };
    }, [E, T, c, h]), f.useEffect(() => () => {
      E && (h.layers.delete(E), h.layersWithOutsidePointerEventsDisabled.delete(E), Od());
    }, [E, h]), f.useEffect(() => {
      const W = /* @__PURE__ */ gt(() => w({}), "handleUpdate");
      return document.addEventListener(_d, W), () => document.removeEventListener(_d, W);
    }, []), /* @__PURE__ */ U.jsx(
      Je.div,
      {
        ...b,
        ref: C,
        style: {
          pointerEvents: q ? P ? "auto" : "none" : void 0,
          ...o.style
        },
        onFocusCapture: Pe(o.onFocusCapture, Z.onFocusCapture),
        onBlurCapture: Pe(o.onBlurCapture, Z.onBlurCapture),
        onPointerDownCapture: Pe(
          o.onPointerDownCapture,
          z.onPointerDownCapture
        )
      }
    );
  }, "DismissableLayer")
);
function e0() {
  const a = f.useContext(Wb), [o, i] = f.useState(null);
  return f.useEffect(() => {
    if (o)
      return a.dismissableSurfaces.add(o), () => {
        a.dismissableSurfaces.delete(o);
      };
  }, [o, a.dismissableSurfaces]), i;
}
gt(e0, "useDismissableLayerSurface");
var jT = /* @__PURE__ */ gt(() => !0, "IS_TRUE");
function t0(a, o) {
  const {
    ownerDocument: i = globalThis?.document,
    deferPointerDownOutside: c = !1,
    isDeferredPointerDownOutsideRef: s,
    dismissableSurfaces: d,
    shouldHandlePointerDownOutside: m = jT
  } = o, v = Hn(a), y = f.useRef(!1), g = f.useRef(!1), b = f.useRef(/* @__PURE__ */ new Map()), h = f.useRef(() => {
  });
  return f.useEffect(() => {
    function E() {
      g.current = !1, s.current = !1, b.current.clear();
    }
    gt(E, "resetOutsideInteraction");
    function x() {
      return Array.from(b.current.values()).some(Boolean);
    }
    gt(x, "isOutsideInteractionIntercepted");
    function T(R) {
      if (!g.current)
        return;
      const N = R.target;
      N instanceof Node && [...d].some((P) => P.contains(N)) || b.current.set(R.type, !0), R.type === "click" && window.setTimeout(() => {
        g.current && h.current();
      }, 0);
    }
    gt(T, "handleInteractionCapture");
    function w(R) {
      g.current && b.current.set(R.type, !1);
    }
    gt(w, "handleInteractionBubble");
    const C = /* @__PURE__ */ gt((R) => {
      if (R.target && !y.current) {
        let N = function() {
          i.removeEventListener("click", h.current);
          const P = x();
          E(), P || nm(
            zT,
            v,
            q,
            { discrete: !0 }
          );
        };
        if (gt(N, "handleAndDispatchPointerDownOutsideEvent"), !m(R.target)) {
          i.removeEventListener("click", h.current), E(), y.current = !1;
          return;
        }
        const q = { originalEvent: R };
        g.current = !0, s.current = c && R.button === 0, b.current.clear(), !c || R.button !== 0 ? N() : (i.removeEventListener("click", h.current), h.current = N, i.addEventListener("click", h.current, { once: !0 }));
      } else
        i.removeEventListener("click", h.current), E();
      y.current = !1;
    }, "handlePointerDown"), _ = [
      "pointerup",
      "mousedown",
      "mouseup",
      "touchstart",
      "touchend",
      "click"
    ];
    for (const R of _)
      i.addEventListener(R, T, !0), i.addEventListener(R, w);
    const A = window.setTimeout(() => {
      i.addEventListener("pointerdown", C);
    }, 0);
    return () => {
      window.clearTimeout(A), i.removeEventListener("pointerdown", C), i.removeEventListener("click", h.current);
      for (const R of _)
        i.removeEventListener(R, T, !0), i.removeEventListener(R, w);
    };
  }, [
    i,
    v,
    c,
    s,
    d,
    m
  ]), {
    // ensures we check React component tree (not just DOM tree)
    onPointerDownCapture: /* @__PURE__ */ gt(() => y.current = !0, "onPointerDownCapture")
  };
}
gt(t0, "usePointerDownOutside");
function n0(a, o = globalThis?.document) {
  const i = Hn(a), c = f.useRef(!1);
  return f.useEffect(() => {
    const s = /* @__PURE__ */ gt((d) => {
      d.target && !c.current && nm(UT, i, { originalEvent: d }, {
        discrete: !1
      });
    }, "handleFocus");
    return o.addEventListener("focusin", s), () => o.removeEventListener("focusin", s);
  }, [o, i]), {
    onFocusCapture: /* @__PURE__ */ gt(() => c.current = !0, "onFocusCapture"),
    onBlurCapture: /* @__PURE__ */ gt(() => c.current = !1, "onBlurCapture")
  };
}
gt(n0, "useFocusOutside");
function Od() {
  const a = new CustomEvent(_d);
  document.dispatchEvent(a);
}
gt(Od, "dispatchUpdate");
function nm(a, o, i, { discrete: c }) {
  const s = i.originalEvent.target, d = new CustomEvent(a, { bubbles: !1, cancelable: !0, detail: i });
  o && s.addEventListener(a, o, { once: !0 }), c ? Vb(s, d) : s.dispatchEvent(d);
}
gt(nm, "handleAndDispatchCustomEvent");
var LT = Object.defineProperty, lm = (a, o) => LT(a, "name", { value: o, configurable: !0 }), Uc = 0, Oo = null;
function HT(a) {
  return lu(), a.children;
}
lm(HT, "FocusGuards");
function lu() {
  f.useEffect(() => {
    Oo || (Oo = { start: Rd(), end: Rd() });
    const { start: a, end: o } = Oo;
    return document.body.firstElementChild !== a && document.body.insertAdjacentElement("afterbegin", a), document.body.lastElementChild !== o && document.body.insertAdjacentElement("beforeend", o), Uc++, () => {
      Uc === 1 && (Oo?.start.remove(), Oo?.end.remove(), Oo = null), Uc = Math.max(0, Uc - 1);
    };
  }, []);
}
lm(lu, "useFocusGuards");
function Rd() {
  const a = document.createElement("span");
  return a.setAttribute("data-radix-focus-guard", ""), a.tabIndex = 0, a.style.outline = "none", a.style.opacity = "0", a.style.position = "fixed", a.style.pointerEvents = "none", a;
}
lm(Rd, "createFocusGuard");
var BT = Object.defineProperty, it = (a, o) => BT(a, "name", { value: o, configurable: !0 }), ud = "focusScope.autoFocusOnMount", sd = "focusScope.autoFocusOnUnmount", Ry = { bubbles: !1, cancelable: !0 }, l0 = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ it(function(o, i) {
    const {
      loop: c = !1,
      trapped: s = !1,
      branches: d,
      onMountAutoFocus: m,
      onUnmountAutoFocus: v,
      ...y
    } = o, [g, b] = f.useState(null), h = Hn(m), E = Hn(v), x = f.useRef(null), T = Ze(i, b), w = f.useRef(d);
    f.useEffect(() => {
      w.current = d;
    });
    const C = f.useCallback(
      (R) => R ? g?.contains(R) ? !0 : !!w.current?.some((N) => N.contains(R)) : !1,
      [g]
    ), _ = f.useRef({
      paused: !1,
      pause() {
        this.paused = !0;
      },
      resume() {
        this.paused = !1;
      }
    }).current;
    f.useEffect(() => {
      if (s) {
        let R = function(B) {
          if (_.paused || !g) return;
          const z = B.target;
          C(z) ? x.current = z : ll(x.current, { select: !0 });
        }, N = function(B) {
          if (_.paused || !g) return;
          const z = B.relatedTarget;
          z !== null && (C(z) || ll(x.current, { select: !0 }));
        }, q = function(B) {
          if (document.activeElement === document.body)
            for (const Z of B)
              Z.removedNodes.length > 0 && ll(g);
        };
        it(R, "handleFocusIn"), it(N, "handleFocusOut"), it(q, "handleMutations"), document.addEventListener("focusin", R), document.addEventListener("focusout", N);
        const P = new MutationObserver(q);
        return g && P.observe(g, { childList: !0, subtree: !0 }), () => {
          document.removeEventListener("focusin", R), document.removeEventListener("focusout", N), P.disconnect();
        };
      }
    }, [s, g, _.paused, C]), f.useEffect(() => {
      if (g) {
        Ay.add(_);
        const R = document.activeElement;
        if (!g.contains(R)) {
          const q = new CustomEvent(ud, Ry);
          g.addEventListener(ud, h), g.dispatchEvent(q), q.defaultPrevented || (c0(m0(am(g)), { select: !0 }), document.activeElement === R && ll(g));
        }
        return () => {
          g.removeEventListener(ud, h);
          const q = g.ownerDocument, P = CustomEvent;
          setTimeout(() => {
            const B = new P(sd, Ry);
            g.addEventListener(sd, E), g.dispatchEvent(B), B.defaultPrevented || ll(R ?? q.body, { select: !0 }), g.removeEventListener(sd, E), Ay.remove(_);
          }, 0);
        };
      }
    }, [g, h, E, _]);
    const A = f.useCallback(
      (R) => {
        if (!c && !s || _.paused) return;
        const N = R.key === "Tab" && !R.altKey && !R.ctrlKey && !R.metaKey, q = document.activeElement;
        if (N && q) {
          const P = R.currentTarget, [B, z] = u0(P);
          B && z ? !R.shiftKey && q === z ? (R.preventDefault(), c && ll(B, { select: !0 })) : R.shiftKey && q === B && (R.preventDefault(), c && ll(z, { select: !0 })) : q === P && R.preventDefault();
        }
      },
      [c, s, _.paused]
    );
    return /* @__PURE__ */ U.jsx(Je.div, { tabIndex: -1, ...y, ref: T, onKeyDown: A });
  }, "FocusScope")
), a0 = f.createContext(null);
function o0({ registry: a, children: o }) {
  return a ? /* @__PURE__ */ U.jsx(a0.Provider, { value: a, children: o }) : o;
}
it(o0, "FocusScopeBranchProvider");
function r0() {
  const [a, o] = f.useState([]), i = f.useMemo(
    () => ({
      add: /* @__PURE__ */ it((c) => o((s) => s.includes(c) ? s : [...s, c]), "add"),
      remove: /* @__PURE__ */ it((c) => o((s) => s.filter((d) => d !== c)), "remove")
    }),
    []
  );
  return { nodes: a, registry: i };
}
it(r0, "useFocusScopeBranchRegistry");
function i0(a) {
  const o = f.useContext(a0);
  f.useEffect(() => {
    if (!(!a || !o))
      return o.add(a), () => o.remove(a);
  }, [a, o]);
}
it(i0, "useFocusScopeBranch");
function c0(a, { select: o = !1 } = {}) {
  const i = document.activeElement;
  for (const c of a)
    if (ll(c, { select: o }), document.activeElement !== i) return;
}
it(c0, "focusFirst");
function u0(a) {
  const o = am(a), i = Ad(o, a), c = Ad(o.reverse(), a);
  return [i, c];
}
it(u0, "getTabbableEdges");
function am(a) {
  const o = [], c = a.ownerDocument.createTreeWalker(a, NodeFilter.SHOW_ELEMENT, {
    acceptNode: /* @__PURE__ */ it((s) => {
      const d = s.tagName === "INPUT" && s.type === "hidden";
      return s.disabled || s.hidden || d ? NodeFilter.FILTER_SKIP : s.tabIndex >= 0 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
    }, "acceptNode")
  });
  for (; c.nextNode(); )
    o.push(c.currentNode);
  return o;
}
it(am, "getTabbableCandidates");
function Ad(a, o) {
  const i = typeof o.checkVisibility == "function" && o.checkVisibility({ checkVisibilityCSS: !0 });
  for (const c of a)
    if (!(i ? !c.checkVisibility({ checkVisibilityCSS: !0 }) : s0(c, { upTo: o })))
      return c;
}
it(Ad, "findVisible");
function s0(a, { upTo: o }) {
  if (getComputedStyle(a).visibility === "hidden") return !0;
  for (; a; ) {
    if (o !== void 0 && a === o) return !1;
    if (getComputedStyle(a).display === "none") return !0;
    a = a.parentElement;
  }
  return !1;
}
it(s0, "isHidden");
function f0(a) {
  return a.tagName === "INPUT" && typeof a.select == "function";
}
it(f0, "isSelectableInput");
function ll(a, { select: o = !1 } = {}) {
  if (a && a.focus) {
    const c = (a.ownerDocument ?? document).activeElement;
    a.focus({ preventScroll: !0 }), a !== c && f0(a) && o && a.select();
  }
}
it(ll, "focus");
var Ay = d0();
function d0() {
  let a = [];
  return {
    add(o) {
      const i = a[0];
      o !== i && i?.pause(), a = Nd(a, o), a.unshift(o);
    },
    remove(o) {
      a = Nd(a, o), a[0]?.resume();
    }
  };
}
it(d0, "createFocusScopesStack");
function Nd(a, o) {
  const i = [...a], c = i.indexOf(o);
  return c !== -1 && i.splice(c, 1), i;
}
it(Nd, "arrayRemove");
function m0(a) {
  return a.filter((o) => o.tagName !== "A");
}
it(m0, "removeLinks");
var kT = Object.defineProperty, PT = (a, o) => kT(a, "name", { value: o, configurable: !0 }), GT = Fl[" useId ".trim().toString()] || (() => {
}), IT = 0;
function Oa(a) {
  const [o, i] = f.useState(GT());
  return ct(() => {
    a || i((c) => c ?? String(IT++));
  }, [a]), a || (o ? `radix-${o}` : "");
}
PT(Oa, "useId");
const VT = ["top", "right", "bottom", "left"], Xl = Math.min, al = Math.max, Fc = Math.round, jc = Math.floor, ol = (a) => ({
  x: a,
  y: a
}), YT = {
  left: "right",
  right: "left",
  bottom: "top",
  top: "bottom"
};
function v0(a, o, i) {
  return al(a, Xl(o, i));
}
function rl(a, o) {
  return typeof a == "function" ? a(o) : a;
}
function Kl(a) {
  return a.split("-")[0];
}
function Ho(a) {
  return a.split("-")[1];
}
function om(a) {
  return a === "x" ? "y" : "x";
}
function rm(a) {
  return a === "y" ? "height" : "width";
}
function Ln(a) {
  const o = a[0];
  return o === "t" || o === "b" ? "y" : "x";
}
function im(a) {
  return om(Ln(a));
}
function qT(a, o, i) {
  i === void 0 && (i = !1);
  const c = Ho(a), s = im(a), d = rm(s);
  let m = s === "x" ? c === (i ? "end" : "start") ? "right" : "left" : c === "start" ? "bottom" : "top";
  return o.reference[d] > o.floating[d] && (m = $c(m)), [m, $c(m)];
}
function XT(a) {
  const o = $c(a);
  return [Md(a), o, Md(o)];
}
function Md(a) {
  return a.includes("start") ? a.replace("start", "end") : a.replace("end", "start");
}
const Ny = ["left", "right"], My = ["right", "left"], KT = ["top", "bottom"], QT = ["bottom", "top"];
function ZT(a, o, i) {
  switch (a) {
    case "top":
    case "bottom":
      return i ? o ? My : Ny : o ? Ny : My;
    case "left":
    case "right":
      return o ? KT : QT;
    default:
      return [];
  }
}
function FT(a, o, i, c) {
  const s = Ho(a);
  let d = ZT(Kl(a), i === "start", c);
  return s && (d = d.map((m) => m + "-" + s), o && (d = d.concat(d.map(Md)))), d;
}
function $c(a) {
  const o = Kl(a);
  return YT[o] + a.slice(o.length);
}
function $T(a) {
  var o, i, c, s;
  return {
    top: (o = a.top) != null ? o : 0,
    right: (i = a.right) != null ? i : 0,
    bottom: (c = a.bottom) != null ? c : 0,
    left: (s = a.left) != null ? s : 0
  };
}
function p0(a) {
  return typeof a != "number" ? $T(a) : {
    top: a,
    right: a,
    bottom: a,
    left: a
  };
}
function Jc(a) {
  const {
    x: o,
    y: i,
    width: c,
    height: s
  } = a;
  return {
    width: c,
    height: s,
    top: i,
    left: o,
    right: o + c,
    bottom: i + s,
    x: o,
    y: i
  };
}
function Dy(a, o, i) {
  let {
    reference: c,
    floating: s
  } = a;
  const d = Ln(o), m = im(o), v = rm(m), y = Kl(o), g = d === "y", b = c.x + c.width / 2 - s.width / 2, h = c.y + c.height / 2 - s.height / 2, E = c[v] / 2 - s[v] / 2;
  let x;
  switch (y) {
    case "top":
      x = {
        x: b,
        y: c.y - s.height
      };
      break;
    case "bottom":
      x = {
        x: b,
        y: c.y + c.height
      };
      break;
    case "right":
      x = {
        x: c.x + c.width,
        y: h
      };
      break;
    case "left":
      x = {
        x: c.x - s.width,
        y: h
      };
      break;
    default:
      x = {
        x: c.x,
        y: c.y
      };
  }
  const T = Ho(o);
  return T && (x[m] += E * (T === "end" ? 1 : -1) * (i && g ? -1 : 1)), x;
}
async function JT(a, o) {
  var i;
  o === void 0 && (o = {});
  const {
    x: c,
    y: s,
    platform: d,
    rects: m,
    elements: v,
    strategy: y
  } = a, {
    boundary: g = "clippingAncestors",
    rootBoundary: b = "viewport",
    elementContext: h = "floating",
    altBoundary: E = !1,
    padding: x = 0
  } = rl(o, a), T = p0(x), C = v[E ? h === "floating" ? "reference" : "floating" : h], _ = Jc(await d.getClippingRect({
    element: (i = await (d.isElement == null ? void 0 : d.isElement(C))) == null || i ? C : C.contextElement || await (d.getDocumentElement == null ? void 0 : d.getDocumentElement(v.floating)),
    boundary: g,
    rootBoundary: b,
    strategy: y
  })), A = h === "floating" ? {
    x: c,
    y: s,
    width: m.floating.width,
    height: m.floating.height
  } : m.reference, R = await (d.getOffsetParent == null ? void 0 : d.getOffsetParent(v.floating)), N = await (d.isElement == null ? void 0 : d.isElement(R)) && await (d.getScale == null ? void 0 : d.getScale(R)) || {
    x: 1,
    y: 1
  }, q = Jc(d.convertOffsetParentRelativeRectToViewportRelativeRect ? await d.convertOffsetParentRelativeRectToViewportRelativeRect({
    elements: v,
    rect: A,
    offsetParent: R,
    strategy: y
  }) : A);
  return {
    top: (_.top - q.top + T.top) / N.y,
    bottom: (q.bottom - _.bottom + T.bottom) / N.y,
    left: (_.left - q.left + T.left) / N.x,
    right: (q.right - _.right + T.right) / N.x
  };
}
const WT = 50, e_ = async (a, o, i) => {
  const {
    placement: c = "bottom",
    strategy: s = "absolute",
    middleware: d = [],
    platform: m
  } = i, v = m.detectOverflow ? m : {
    ...m,
    detectOverflow: JT
  }, y = await (m.isRTL == null ? void 0 : m.isRTL(o));
  let g = await m.getElementRects({
    reference: a,
    floating: o,
    strategy: s
  }), {
    x: b,
    y: h
  } = Dy(g, c, y), E = c, x = 0;
  const T = {};
  for (let w = 0; w < d.length; w++) {
    const C = d[w];
    if (!C)
      continue;
    const {
      name: _,
      fn: A
    } = C, {
      x: R,
      y: N,
      data: q,
      reset: P
    } = await A({
      x: b,
      y: h,
      initialPlacement: c,
      placement: E,
      strategy: s,
      middlewareData: T,
      rects: g,
      platform: v,
      elements: {
        reference: a,
        floating: o
      }
    });
    b = R ?? b, h = N ?? h, T[_] = {
      ...T[_],
      ...q
    }, P && x < WT && (x++, typeof P == "object" && (P.placement && (E = P.placement), P.rects && (g = P.rects === !0 ? await m.getElementRects({
      reference: a,
      floating: o,
      strategy: s
    }) : P.rects), {
      x: b,
      y: h
    } = Dy(g, E, y)), w = -1);
  }
  return {
    x: b,
    y: h,
    placement: E,
    strategy: s,
    middlewareData: T
  };
}, t_ = (a) => ({
  name: "arrow",
  options: a,
  async fn(o) {
    const {
      x: i,
      y: c,
      placement: s,
      rects: d,
      platform: m,
      elements: v,
      middlewareData: y
    } = o, {
      element: g,
      padding: b = 0
    } = rl(a, o) || {};
    if (g == null)
      return {};
    const h = p0(b), E = {
      x: i,
      y: c
    }, x = im(s), T = rm(x), w = await m.getDimensions(g), C = x === "y", _ = C ? "top" : "left", A = C ? "bottom" : "right", R = C ? "clientHeight" : "clientWidth", N = d.reference[T] + d.reference[x] - E[x] - d.floating[T], q = E[x] - d.reference[x], P = await (m.getOffsetParent == null ? void 0 : m.getOffsetParent(g));
    let B = P ? P[R] : 0;
    (!B || !await (m.isElement == null ? void 0 : m.isElement(P))) && (B = v.floating[R] || d.floating[T]);
    const z = N / 2 - q / 2, Z = B / 2 - w[T] / 2 - 1, le = Xl(h[_], Z), J = Xl(h[A], Z), W = B - w[T] - J, oe = B / 2 - w[T] / 2 + z, re = v0(le, oe, W), ae = !y.arrow && Ho(s) != null && oe !== re && d.reference[T] / 2 - (oe < le ? le : J) - w[T] / 2 < 0, L = ae ? oe < le ? oe - le : oe - W : 0;
    return {
      [x]: E[x] + L,
      data: {
        [x]: re,
        centerOffset: oe - re - L,
        ...ae && {
          alignmentOffset: L
        }
      },
      reset: ae
    };
  }
}), n_ = function(a) {
  return a === void 0 && (a = {}), {
    name: "flip",
    options: a,
    async fn(o) {
      var i, c;
      const {
        placement: s,
        middlewareData: d,
        rects: m,
        initialPlacement: v,
        platform: y,
        elements: g
      } = o, {
        mainAxis: b = !0,
        crossAxis: h = !0,
        fallbackPlacements: E,
        fallbackStrategy: x = "bestFit",
        fallbackAxisSideDirection: T = "none",
        flipAlignment: w = !0,
        ...C
      } = rl(a, o);
      if ((i = d.arrow) != null && i.alignmentOffset)
        return {};
      const _ = Kl(s), A = Ln(v), R = Kl(v) === v, N = await (y.isRTL == null ? void 0 : y.isRTL(g.floating)), q = E || (R || !w ? [$c(v)] : XT(v)), P = T !== "none";
      !E && P && q.push(...FT(v, w, T, N));
      const B = [v, ...q], z = await y.detectOverflow(o, C), Z = [];
      let le = ((c = d.flip) == null ? void 0 : c.overflows) || [];
      if (b && Z.push(z[_]), h) {
        const re = qT(s, m, N);
        Z.push(z[re[0]], z[re[1]]);
      }
      if (le = [...le, {
        placement: s,
        overflows: Z
      }], !Z.every((re) => re <= 0)) {
        var J, W;
        const re = (((J = d.flip) == null ? void 0 : J.index) || 0) + 1, ae = B[re];
        if (ae && (!(h === "alignment" ? A !== Ln(ae) : !1) || // We leave the current main axis only if every placement on that axis
        // overflows the main axis.
        le.every((F) => Ln(F.placement) === A ? F.overflows[0] > 0 : !0)))
          return {
            data: {
              index: re,
              overflows: le
            },
            reset: {
              placement: ae
            }
          };
        let L = (W = le.filter((ee) => ee.overflows[0] <= 0).sort((ee, F) => ee.overflows[1] - F.overflows[1])[0]) == null ? void 0 : W.placement;
        if (!L)
          switch (x) {
            case "bestFit": {
              var oe;
              const ee = (oe = le.filter((F) => {
                if (P) {
                  const $ = Ln(F.placement);
                  return $ === A || // Create a bias to the `y` side axis due to horizontal
                  // reading directions favoring greater width.
                  $ === "y";
                }
                return !0;
              }).map((F) => [F.placement, F.overflows.filter(($) => $ > 0).reduce(($, Y) => $ + Y, 0)]).sort((F, $) => F[1] - $[1])[0]) == null ? void 0 : oe[0];
              ee && (L = ee);
              break;
            }
            case "initialPlacement":
              L = v;
              break;
          }
        if (s !== L)
          return {
            reset: {
              placement: L
            }
          };
      }
      return {};
    }
  };
};
function zy(a, o) {
  return {
    top: a.top - o.height,
    right: a.right - o.width,
    bottom: a.bottom - o.height,
    left: a.left - o.width
  };
}
function Uy(a) {
  return VT.some((o) => a[o] >= 0);
}
const l_ = function(a) {
  return a === void 0 && (a = {}), {
    name: "hide",
    options: a,
    async fn(o) {
      const {
        rects: i,
        platform: c
      } = o, {
        strategy: s = "referenceHidden",
        ...d
      } = rl(a, o);
      switch (s) {
        case "referenceHidden": {
          const m = await c.detectOverflow(o, {
            ...d,
            elementContext: "reference"
          }), v = zy(m, i.reference);
          return {
            data: {
              referenceHiddenOffsets: v,
              referenceHidden: Uy(v)
            }
          };
        }
        case "escaped": {
          const m = await c.detectOverflow(o, {
            ...d,
            altBoundary: !0
          }), v = zy(m, i.floating);
          return {
            data: {
              escapedOffsets: v,
              escaped: Uy(v)
            }
          };
        }
        default:
          return {};
      }
    }
  };
}, h0 = /* @__PURE__ */ new Set(["left", "top"]);
async function a_(a, o) {
  const {
    placement: i,
    platform: c,
    elements: s
  } = a, d = await (c.isRTL == null ? void 0 : c.isRTL(s.floating)), m = Kl(i), v = Ho(i), y = Ln(i) === "y", g = h0.has(m) ? -1 : 1, b = d && y ? -1 : 1, h = rl(o, a);
  let {
    mainAxis: E,
    crossAxis: x,
    alignmentAxis: T
  } = typeof h == "number" ? {
    mainAxis: h,
    crossAxis: 0,
    alignmentAxis: null
  } : {
    mainAxis: h.mainAxis || 0,
    crossAxis: h.crossAxis || 0,
    alignmentAxis: h.alignmentAxis
  };
  return v && typeof T == "number" && (x = v === "end" ? T * -1 : T), y ? {
    x: x * b,
    y: E * g
  } : {
    x: E * g,
    y: x * b
  };
}
const o_ = function(a) {
  return a === void 0 && (a = 0), {
    name: "offset",
    options: a,
    async fn(o) {
      var i, c;
      const {
        x: s,
        y: d,
        placement: m,
        middlewareData: v
      } = o, y = await a_(o, a);
      return m === ((i = v.offset) == null ? void 0 : i.placement) && (c = v.arrow) != null && c.alignmentOffset ? {} : {
        x: s + y.x,
        y: d + y.y,
        data: {
          ...y,
          placement: m
        }
      };
    }
  };
}, r_ = function(a) {
  return a === void 0 && (a = {}), {
    name: "shift",
    options: a,
    async fn(o) {
      const {
        x: i,
        y: c,
        placement: s,
        platform: d
      } = o, {
        mainAxis: m = !0,
        crossAxis: v = !1,
        limiter: y = {
          fn: (A) => {
            let {
              x: R,
              y: N
            } = A;
            return {
              x: R,
              y: N
            };
          }
        },
        ...g
      } = rl(a, o), b = {
        x: i,
        y: c
      }, h = await d.detectOverflow(o, g), E = Ln(s), x = om(E);
      let T = b[x], w = b[E];
      const C = (A, R) => v0(R + h[A === "y" ? "top" : "left"], R, R - h[A === "y" ? "bottom" : "right"]);
      m && (T = C(x, T)), v && (w = C(E, w));
      const _ = y.fn({
        ...o,
        [x]: T,
        [E]: w
      });
      return {
        ..._,
        data: {
          x: _.x - i,
          y: _.y - c,
          enabled: {
            [x]: m,
            [E]: v
          }
        }
      };
    }
  };
}, i_ = function(a) {
  return a === void 0 && (a = {}), {
    options: a,
    fn(o) {
      var i, c;
      const {
        x: s,
        y: d,
        placement: m,
        rects: v,
        middlewareData: y
      } = o, {
        offset: g = 0,
        mainAxis: b = !0,
        crossAxis: h = !0
      } = rl(a, o), E = {
        x: s,
        y: d
      }, x = Ln(m), T = om(x);
      let w = E[T], C = E[x];
      const _ = rl(g, o), A = typeof _ == "number" ? {
        mainAxis: _,
        crossAxis: 0
      } : {
        mainAxis: (i = _.mainAxis) != null ? i : 0,
        crossAxis: (c = _.crossAxis) != null ? c : 0
      };
      if (b) {
        const q = T === "y" ? "height" : "width", P = v.reference[T] - v.floating[q] + A.mainAxis, B = v.reference[T] + v.reference[q] - A.mainAxis;
        w < P ? w = P : w > B && (w = B);
      }
      if (h) {
        var R, N;
        const q = T === "y" ? "width" : "height", P = h0.has(Kl(m)), B = v.reference[x] - v.floating[q] + (P && ((R = y.offset) == null ? void 0 : R[x]) || 0) + (P ? 0 : A.crossAxis), z = v.reference[x] + v.reference[q] + (P ? 0 : ((N = y.offset) == null ? void 0 : N[x]) || 0) - (P ? A.crossAxis : 0);
        C < B ? C = B : C > z && (C = z);
      }
      return {
        [T]: w,
        [x]: C
      };
    }
  };
}, c_ = function(a) {
  return a === void 0 && (a = {}), {
    name: "size",
    options: a,
    async fn(o) {
      const {
        placement: i,
        rects: c,
        platform: s,
        elements: d
      } = o, {
        apply: m = () => {
        },
        ...v
      } = rl(a, o), y = await s.detectOverflow(o, v), g = Kl(i), b = Ho(i), h = Ln(i) === "y", {
        width: E,
        height: x
      } = c.floating;
      let T, w;
      g === "top" || g === "bottom" ? (T = g, w = b === (await (s.isRTL == null ? void 0 : s.isRTL(d.floating)) ? "start" : "end") ? "left" : "right") : (w = g, T = b === "end" ? "top" : "bottom");
      const C = x - y.top - y.bottom, _ = E - y.left - y.right, A = Xl(x - y[T], C), R = Xl(E - y[w], _), N = o.middlewareData.shift, q = !N;
      let P = A, B = R;
      N != null && N.enabled.x && (B = _), N != null && N.enabled.y && (P = C), q && !b && (h ? B = E - 2 * al(y.left, y.right) : P = x - 2 * al(y.top, y.bottom)), await m({
        ...o,
        availableWidth: B,
        availableHeight: P
      });
      const z = await s.getDimensions(d.floating);
      return E !== z.width || x !== z.height ? {
        reset: {
          rects: !0
        }
      } : {};
    }
  };
};
function au() {
  return typeof window < "u";
}
function Bo(a) {
  return g0(a) ? (a.nodeName || "").toLowerCase() : "#document";
}
function Pt(a) {
  var o;
  return (a == null || (o = a.ownerDocument) == null ? void 0 : o.defaultView) || window;
}
function ul(a) {
  var o;
  return (o = (g0(a) ? a.ownerDocument : a.document) || window.document) == null ? void 0 : o.documentElement;
}
function g0(a) {
  return au() ? a instanceof Node || a instanceof Pt(a).Node : !1;
}
function Bn(a) {
  return au() ? a instanceof Element || a instanceof Pt(a).Element : !1;
}
function Wl(a) {
  return au() ? a instanceof HTMLElement || a instanceof Pt(a).HTMLElement : !1;
}
function jy(a) {
  return !au() || typeof ShadowRoot > "u" ? !1 : a instanceof ShadowRoot || a instanceof Pt(a).ShadowRoot;
}
function ou(a) {
  const {
    overflow: o,
    overflowX: i,
    overflowY: c,
    display: s
  } = kn(a);
  return /auto|scroll|overlay|hidden|clip/.test(o + c + i) && s !== "inline" && s !== "contents";
}
function u_(a) {
  return /^(table|td|th)$/.test(Bo(a));
}
function ru(a) {
  try {
    if (a.matches(":popover-open"))
      return !0;
  } catch {
  }
  try {
    return a.matches(":modal");
  } catch {
    return !1;
  }
}
const s_ = /transform|translate|scale|rotate|perspective|filter/, f_ = /paint|layout|strict|content/, _a = (a) => !!a && a !== "none";
let fd;
function cm(a) {
  const o = Bn(a) ? kn(a) : a;
  return _a(o.transform) || _a(o.translate) || _a(o.scale) || _a(o.rotate) || _a(o.perspective) || !um() && (_a(o.backdropFilter) || _a(o.filter)) || s_.test(o.willChange || "") || f_.test(o.contain || "");
}
function d_(a) {
  let o = Ra(a);
  for (; Wl(o) && !Pr(o); ) {
    if (cm(o))
      return o;
    if (ru(o))
      return null;
    o = Ra(o);
  }
  return null;
}
function um() {
  return fd == null && (fd = typeof CSS < "u" && CSS.supports && CSS.supports("-webkit-backdrop-filter", "none")), fd;
}
function Pr(a) {
  return /^(html|body|#document)$/.test(Bo(a));
}
function kn(a) {
  return Pt(a).getComputedStyle(a);
}
function iu(a) {
  return Bn(a) ? {
    scrollLeft: a.scrollLeft,
    scrollTop: a.scrollTop
  } : {
    scrollLeft: a.scrollX,
    scrollTop: a.scrollY
  };
}
function Ra(a) {
  if (Bo(a) === "html")
    return a;
  const o = (
    // Step into the shadow DOM of the parent of a slotted node.
    a.assignedSlot || // DOM Element detected.
    a.parentNode || // ShadowRoot detected.
    jy(a) && a.host || // Fallback.
    ul(a)
  );
  return jy(o) ? o.host : o;
}
function y0(a) {
  const o = Ra(a);
  return Pr(o) ? (a.ownerDocument || a).body : Wl(o) && ou(o) ? o : y0(o);
}
function Gr(a, o, i) {
  var c;
  o === void 0 && (o = []), i === void 0 && (i = !0);
  const s = y0(a), d = s === ((c = a.ownerDocument) == null ? void 0 : c.body), m = Pt(s);
  if (d) {
    const v = Dd(m);
    return o.concat(m, m.visualViewport || [], ou(s) ? s : [], v && i ? Gr(v) : []);
  } else
    return o.concat(s, Gr(s, [], i));
}
function Dd(a) {
  return a.parent && Object.getPrototypeOf(a.parent) ? a.frameElement : null;
}
function b0(a) {
  const o = kn(a);
  let i = parseFloat(o.width) || 0, c = parseFloat(o.height) || 0;
  const s = Wl(a), d = s ? a.offsetWidth : i, m = s ? a.offsetHeight : c, v = Fc(i) !== d || Fc(c) !== m;
  return v && (i = d, c = m), {
    width: i,
    height: c,
    $: v
  };
}
function sm(a) {
  return Bn(a) ? a : a.contextElement;
}
function Do(a) {
  const o = sm(a);
  if (!Wl(o))
    return ol(1);
  const i = o.getBoundingClientRect(), {
    width: c,
    height: s,
    $: d
  } = b0(o);
  let m = (d ? Fc(i.width) : i.width) / c, v = (d ? Fc(i.height) : i.height) / s;
  return (!m || !Number.isFinite(m)) && (m = 1), (!v || !Number.isFinite(v)) && (v = 1), {
    x: m,
    y: v
  };
}
const m_ = /* @__PURE__ */ ol(0);
function S0(a) {
  const o = Pt(a);
  return !um() || !o.visualViewport ? m_ : {
    x: o.visualViewport.offsetLeft,
    y: o.visualViewport.offsetTop
  };
}
function v_(a, o, i) {
  return o === void 0 && (o = !1), !!i && o && i === Pt(a);
}
function Aa(a, o, i, c) {
  o === void 0 && (o = !1), i === void 0 && (i = !1);
  const s = a.getBoundingClientRect(), d = sm(a);
  let m = ol(1);
  o && (c ? Bn(c) && (m = Do(c)) : m = Do(a));
  const v = v_(d, i, c) ? S0(d) : ol(0);
  let y = (s.left + v.x) / m.x, g = (s.top + v.y) / m.y, b = s.width / m.x, h = s.height / m.y;
  if (d && c) {
    const E = Pt(d), x = Bn(c) ? Pt(c) : c;
    let T = E, w = Dd(T);
    for (; w && x !== T; ) {
      const C = Do(w), _ = w.getBoundingClientRect(), A = kn(w), R = _.left + (w.clientLeft + parseFloat(A.paddingLeft)) * C.x, N = _.top + (w.clientTop + parseFloat(A.paddingTop)) * C.y;
      y *= C.x, g *= C.y, b *= C.x, h *= C.y, y += R, g += N, T = Pt(w), w = Dd(T);
    }
  }
  return Jc({
    width: b,
    height: h,
    x: y,
    y: g
  });
}
function cu(a, o) {
  const i = iu(a).scrollLeft;
  return o ? o.left + i : Aa(ul(a)).left + i;
}
function E0(a, o) {
  const i = a.getBoundingClientRect(), c = i.left + o.scrollLeft - cu(a, i), s = i.top + o.scrollTop;
  return {
    x: c,
    y: s
  };
}
function p_(a) {
  let {
    elements: o,
    rect: i,
    offsetParent: c,
    strategy: s
  } = a;
  const d = s === "fixed", m = ul(c), v = o ? ru(o.floating) : !1;
  if (c === m || v && d)
    return i;
  let y = {
    scrollLeft: 0,
    scrollTop: 0
  }, g = ol(1);
  const b = ol(0), h = Wl(c);
  if ((h || !d) && ((Bo(c) !== "body" || ou(m)) && (y = iu(c)), h)) {
    const x = Aa(c);
    g = Do(c), b.x = x.x + c.clientLeft, b.y = x.y + c.clientTop;
  }
  const E = m && !h && !d ? E0(m, y) : ol(0);
  return {
    width: i.width * g.x,
    height: i.height * g.y,
    x: i.x * g.x - y.scrollLeft * g.x + b.x + E.x,
    y: i.y * g.y - y.scrollTop * g.y + b.y + E.y
  };
}
function h_(a) {
  return a.getClientRects ? Array.from(a.getClientRects()) : [];
}
function g_(a) {
  const o = iu(a), i = a.ownerDocument.body, c = al(a.scrollWidth, a.clientWidth, i.scrollWidth, i.clientWidth), s = al(a.scrollHeight, a.clientHeight, i.scrollHeight, i.clientHeight);
  let d = -o.scrollLeft + cu(a);
  const m = -o.scrollTop;
  return kn(i).direction === "rtl" && (d += al(a.clientWidth, i.clientWidth) - c), {
    width: c,
    height: s,
    x: d,
    y: m
  };
}
const y_ = 25;
function b_(a, o, i) {
  i === void 0 && (i = "viewport");
  const c = i === "layoutViewport", s = Pt(a), d = ul(a), m = s.visualViewport;
  let v = d.clientWidth, y = d.clientHeight, g = 0, b = 0;
  if (m) {
    const E = !um() || o === "fixed";
    c ? E || (g = -m.offsetLeft, b = -m.offsetTop) : (v = m.width, y = m.height, E && (g = m.offsetLeft, b = m.offsetTop));
  }
  if (cu(d) <= 0) {
    const E = d.ownerDocument, x = E.body, T = getComputedStyle(x), w = E.compatMode === "CSS1Compat" && parseFloat(T.marginLeft) + parseFloat(T.marginRight) || 0, C = Math.abs(d.clientWidth - x.clientWidth - w), _ = getComputedStyle(d).scrollbarGutter === "stable both-edges" ? C / 2 : C;
    _ <= y_ && (v -= _);
  }
  return {
    width: v,
    height: y,
    x: g,
    y: b
  };
}
function S_(a, o) {
  const i = Aa(a, !0, o === "fixed"), c = i.top + a.clientTop, s = i.left + a.clientLeft, d = Do(a), m = a.clientWidth * d.x, v = a.clientHeight * d.y, y = s * d.x, g = c * d.y;
  return {
    width: m,
    height: v,
    x: y,
    y: g
  };
}
function Ly(a, o, i) {
  let c;
  if (o === "viewport" || o === "layoutViewport")
    c = b_(a, i, o);
  else if (o === "document")
    c = g_(ul(a));
  else if (Bn(o))
    c = S_(o, i);
  else {
    const s = S0(a);
    c = {
      x: o.x - s.x,
      y: o.y - s.y,
      width: o.width,
      height: o.height
    };
  }
  return Jc(c);
}
function E_(a, o) {
  const i = o.get(a);
  if (i)
    return i;
  let c = Gr(a, [], !1).filter((v) => Bn(v) && Bo(v) !== "body"), s = null;
  const d = kn(a).position === "fixed";
  let m = d ? Ra(a) : a;
  for (; Bn(m) && !Pr(m); ) {
    const v = kn(m), y = cm(m), g = s ? s.position : d ? "fixed" : "";
    !y && (g === "fixed" || g === "absolute" && v.position === "static") ? c = c.filter((h) => h !== m) : s = v, m = Ra(m);
  }
  return o.set(a, c), c;
}
function C_(a) {
  let {
    element: o,
    boundary: i,
    rootBoundary: c,
    strategy: s
  } = a;
  const m = [...i === "clippingAncestors" ? ru(o) ? [] : E_(o, this._c) : [].concat(i), c], v = Ly(o, m[0], s);
  let y = v.top, g = v.right, b = v.bottom, h = v.left;
  for (let E = 1; E < m.length; E++) {
    const x = Ly(o, m[E], s);
    y = al(x.top, y), g = Xl(x.right, g), b = Xl(x.bottom, b), h = al(x.left, h);
  }
  return {
    width: g - h,
    height: b - y,
    x: h,
    y
  };
}
function x_(a) {
  const {
    width: o,
    height: i
  } = b0(a);
  return {
    width: o,
    height: i
  };
}
function w_(a, o, i) {
  const c = Wl(o), s = ul(o), d = i === "fixed", m = Aa(a, !0, d, o);
  let v = {
    scrollLeft: 0,
    scrollTop: 0
  };
  const y = ol(0);
  if ((c || !d) && ((Bo(o) !== "body" || ou(s)) && (v = iu(o)), c)) {
    const E = Aa(o, !0, d, o);
    y.x = E.x + o.clientLeft, y.y = E.y + o.clientTop;
  }
  !c && s && (y.x = cu(s));
  const g = s && !c && !d ? E0(s, v) : ol(0), b = m.left + v.scrollLeft - y.x - g.x, h = m.top + v.scrollTop - y.y - g.y;
  return {
    x: b,
    y: h,
    width: m.width,
    height: m.height
  };
}
function dd(a) {
  return kn(a).position === "static";
}
function Hy(a, o) {
  if (!Wl(a) || kn(a).position === "fixed")
    return null;
  if (o)
    return o(a);
  let i = a.offsetParent;
  return ul(a) === i && (i = i.ownerDocument.body), i;
}
function C0(a, o) {
  const i = Pt(a);
  if (ru(a))
    return i;
  if (!Wl(a)) {
    let s = Ra(a);
    for (; s && !Pr(s); ) {
      if (Bn(s) && !dd(s))
        return s;
      s = Ra(s);
    }
    return i;
  }
  let c = Hy(a, o);
  for (; c && u_(c) && dd(c); )
    c = Hy(c, o);
  return c && Pr(c) && dd(c) && !cm(c) ? i : c || d_(a) || i;
}
const T_ = async function(a) {
  const o = this.getOffsetParent || C0, i = this.getDimensions, c = await i(a.floating);
  return {
    reference: w_(a.reference, await o(a.floating), a.strategy),
    floating: {
      x: 0,
      y: 0,
      width: c.width,
      height: c.height
    }
  };
};
function __(a) {
  return kn(a).direction === "rtl";
}
const O_ = {
  convertOffsetParentRelativeRectToViewportRelativeRect: p_,
  getDocumentElement: ul,
  getClippingRect: C_,
  getOffsetParent: C0,
  getElementRects: T_,
  getClientRects: h_,
  getDimensions: x_,
  getScale: Do,
  isElement: Bn,
  isRTL: __
};
function x0(a, o) {
  return a.x === o.x && a.y === o.y && a.width === o.width && a.height === o.height;
}
function R_(a, o, i) {
  let c = null, s;
  const d = ul(a);
  function m() {
    var b;
    clearTimeout(s), (b = c) == null || b.disconnect(), c = null;
  }
  function v(b, h) {
    b === void 0 && (b = !1), h === void 0 && (h = 1), m();
    const E = a.getBoundingClientRect(), {
      left: x,
      top: T,
      width: w,
      height: C
    } = E;
    if (b || o(), !w || !C)
      return;
    const _ = jc(T), A = jc(d.clientWidth - (x + w)), R = jc(d.clientHeight - (T + C)), N = jc(x), P = {
      rootMargin: -_ + "px " + -A + "px " + -R + "px " + -N + "px",
      threshold: al(0, Xl(1, h)) || 1
    };
    let B = !0;
    function z(Z) {
      const le = Z[0].intersectionRatio;
      if (!x0(E, a.getBoundingClientRect()))
        return v();
      if (le !== h) {
        if (!B)
          return v();
        le ? v(!1, le) : s = setTimeout(() => {
          v(!1, 1e-7);
        }, 1e3);
      }
      B = !1;
    }
    try {
      c = new IntersectionObserver(z, {
        ...P,
        // Handle <iframe>s
        root: d.ownerDocument
      });
    } catch {
      c = new IntersectionObserver(z, P);
    }
    c.observe(a);
  }
  const y = Pt(a), g = () => v(i);
  return y.addEventListener("resize", g), v(!0), () => {
    y.removeEventListener("resize", g), m();
  };
}
function w0(a, o, i, c) {
  c === void 0 && (c = {});
  const {
    ancestorScroll: s = !0,
    ancestorResize: d = !0,
    elementResize: m = typeof ResizeObserver == "function",
    layoutShift: v = typeof IntersectionObserver == "function",
    animationFrame: y = !1
  } = c, g = sm(a), b = s || d ? [...g ? Gr(g) : [], ...o ? Gr(o) : []] : [];
  b.forEach((_) => {
    s && _.addEventListener("scroll", i), d && _.addEventListener("resize", i);
  });
  const h = g && v ? R_(g, i, d) : null;
  let E = -1, x = null;
  m && (x = new ResizeObserver((_) => {
    let [A] = _;
    A && A.target === g && x && o && (x.unobserve(o), cancelAnimationFrame(E), E = requestAnimationFrame(() => {
      var R;
      (R = x) == null || R.observe(o);
    })), i();
  }), g && !y && x.observe(g), o && x.observe(o));
  let T, w = y ? Aa(a) : null;
  y && C();
  function C() {
    const _ = Aa(a);
    w && !x0(w, _) && i(), w = _, T = requestAnimationFrame(C);
  }
  return i(), () => {
    var _;
    b.forEach((A) => {
      s && A.removeEventListener("scroll", i), d && A.removeEventListener("resize", i);
    }), h?.(), (_ = x) == null || _.disconnect(), x = null, y && cancelAnimationFrame(T);
  };
}
const A_ = o_, N_ = r_, M_ = n_, D_ = c_, z_ = l_, By = t_, U_ = i_, j_ = (a, o, i) => {
  const c = /* @__PURE__ */ new Map(), s = i ?? {}, d = {
    ...O_,
    ...s.platform,
    _c: c
  };
  return e_(a, o, {
    ...s,
    platform: d
  });
};
var L_ = typeof document < "u", H_ = function() {
}, Yc = L_ ? f.useLayoutEffect : H_;
function Wc(a, o) {
  if (a === o)
    return !0;
  if (typeof a != typeof o)
    return !1;
  if (typeof a == "function" && a.toString() === o.toString())
    return !0;
  let i, c, s;
  if (a && o && typeof a == "object") {
    if (Array.isArray(a)) {
      if (i = a.length, i !== o.length) return !1;
      for (c = i; c-- !== 0; )
        if (!Wc(a[c], o[c]))
          return !1;
      return !0;
    }
    if (s = Object.keys(a), i = s.length, i !== Object.keys(o).length)
      return !1;
    for (c = i; c-- !== 0; )
      if (!{}.hasOwnProperty.call(o, s[c]))
        return !1;
    for (c = i; c-- !== 0; ) {
      const d = s[c];
      if (!(d === "_owner" && a.$$typeof) && !Wc(a[d], o[d]))
        return !1;
    }
    return !0;
  }
  return a !== a && o !== o;
}
function T0(a) {
  return typeof window > "u" ? 1 : (a.ownerDocument.defaultView || window).devicePixelRatio || 1;
}
function ky(a, o) {
  const i = T0(a);
  return Math.round(o * i) / i;
}
function md(a) {
  const o = f.useRef(a);
  return Yc(() => {
    o.current = a;
  }), o;
}
function _0(a) {
  a === void 0 && (a = {});
  const {
    placement: o = "bottom",
    strategy: i = "absolute",
    middleware: c = [],
    platform: s,
    elements: {
      reference: d,
      floating: m
    } = {},
    transform: v = !0,
    whileElementsMounted: y,
    open: g
  } = a, [b, h] = f.useState({
    x: 0,
    y: 0,
    strategy: i,
    placement: o,
    middlewareData: {},
    isPositioned: !1
  }), [E, x] = f.useState(c);
  Wc(E, c) || x(c);
  const [T, w] = f.useState(null), [C, _] = f.useState(null), A = f.useCallback((F) => {
    F !== P.current && (P.current = F, w(F));
  }, []), R = f.useCallback((F) => {
    F !== B.current && (B.current = F, _(F));
  }, []), N = d || T, q = m || C, P = f.useRef(null), B = f.useRef(null), z = f.useRef(b), Z = y != null, le = md(y), J = md(s), W = md(g), oe = f.useCallback(() => {
    if (!P.current || !B.current)
      return;
    const F = {
      placement: o,
      strategy: i,
      middleware: E
    };
    J.current && (F.platform = J.current), j_(P.current, B.current, F).then(($) => {
      const Y = {
        ...$,
        // The floating element's position may be recomputed while it's closed
        // but still mounted (such as when transitioning out). To ensure
        // `isPositioned` will be `false` initially on the next open, avoid
        // setting it to `true` when `open === false` (must be specified).
        isPositioned: W.current !== !1
      };
      re.current && !Wc(z.current, Y) && (z.current = Y, Da.flushSync(() => {
        h(Y);
      }));
    });
  }, [E, o, i, J, W]);
  Yc(() => {
    g === !1 && z.current.isPositioned && (z.current.isPositioned = !1, h((F) => ({
      ...F,
      isPositioned: !1
    })));
  }, [g]);
  const re = f.useRef(!1);
  Yc(() => (re.current = !0, () => {
    re.current = !1;
  }), []), Yc(() => {
    if (N && (P.current = N), q && (B.current = q), N && q) {
      if (le.current)
        return le.current(N, q, oe);
      oe();
    }
  }, [N, q, oe, le, Z]);
  const ae = f.useMemo(() => ({
    reference: P,
    floating: B,
    setReference: A,
    setFloating: R
  }), [A, R]), L = f.useMemo(() => ({
    reference: N,
    floating: q
  }), [N, q]), ee = f.useMemo(() => {
    const F = {
      position: i,
      left: 0,
      top: 0
    };
    if (!L.floating)
      return F;
    const $ = ky(L.floating, b.x), Y = ky(L.floating, b.y);
    return v ? {
      ...F,
      transform: "translate(" + $ + "px, " + Y + "px)",
      ...T0(L.floating) >= 1.5 && {
        willChange: "transform"
      }
    } : {
      position: i,
      left: $,
      top: Y
    };
  }, [i, v, L.floating, b.x, b.y]);
  return f.useMemo(() => ({
    ...b,
    update: oe,
    refs: ae,
    elements: L,
    floatingStyles: ee
  }), [b, oe, ae, L, ee]);
}
const B_ = (a) => {
  function o(i) {
    return {}.hasOwnProperty.call(i, "current");
  }
  return {
    name: "arrow",
    options: a,
    fn(i) {
      const {
        element: c,
        padding: s
      } = typeof a == "function" ? a(i) : a;
      return c && o(c) ? c.current != null ? By({
        element: c.current,
        padding: s
      }).fn(i) : {} : c ? By({
        element: c,
        padding: s
      }).fn(i) : {};
    }
  };
}, O0 = (a, o) => {
  const i = A_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
}, R0 = (a, o) => {
  const i = N_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
}, A0 = (a, o) => ({
  fn: U_(a).fn,
  options: [a, o]
}), N0 = (a, o) => {
  const i = M_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
}, M0 = (a, o) => {
  const i = D_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
}, D0 = (a, o) => {
  const i = z_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
}, z0 = (a, o) => {
  const i = B_(a);
  return {
    name: i.name,
    fn: i.fn,
    options: [a, o]
  };
};
var k_ = Object.defineProperty, Vl = (a, o) => k_(a, "name", { value: o, configurable: !0 }), Py = {
  Partial: "partial"
}, Gy = {
  Optimized: "optimized",
  Always: "always"
}, U0 = "Popper", [j0, uu] = /* @__PURE__ */ Jl(U0), [P_, L0] = j0(U0), H0 = /* @__PURE__ */ Vl((a) => {
  const { __scopePopper: o, children: i } = a, [c, s] = f.useState(null), [d, m] = f.useState(void 0);
  return /* @__PURE__ */ U.jsx(
    P_,
    {
      scope: o,
      anchor: c,
      onAnchorChange: s,
      placementState: d,
      setPlacementState: m,
      children: i
    }
  );
}, "Popper"), G_ = "PopperAnchor", B0 = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Vl(function(o, i) {
    const { __scopePopper: c, virtualRef: s, ...d } = o, m = L0(G_, c), v = f.useRef(null), y = m.onAnchorChange, g = f.useCallback(
      (w) => {
        v.current = w, w && y(w);
      },
      [y]
    ), b = Ze(i, g), h = f.useRef(null);
    f.useEffect(() => {
      if (!s)
        return;
      const w = h.current;
      h.current = s.current, w !== h.current && y(h.current);
    });
    const E = m.placementState && su(m.placementState), x = E?.[0], T = E?.[1];
    return s ? null : /* @__PURE__ */ U.jsx(
      Je.div,
      {
        "data-radix-popper-side": x,
        "data-radix-popper-align": T,
        ...d,
        ref: b
      }
    );
  }, "PopperAnchor")
), k0 = "PopperContent", [I_, $M] = j0(k0), P0 = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Vl(function(o, i) {
    const {
      __scopePopper: c,
      side: s = "bottom",
      sideOffset: d = 0,
      align: m = "center",
      alignOffset: v = 0,
      arrowPadding: y = 0,
      avoidCollisions: g = !0,
      collisionBoundary: b = [],
      collisionPadding: h = 0,
      sticky: E = Py.Partial,
      hideWhenDetached: x = !1,
      updatePositionStrategy: T = Gy.Optimized,
      onPlaced: w,
      ...C
    } = o, _ = L0(k0, c), [A, R] = f.useState(null), N = Ze(i, R), [q, P] = f.useState(null), B = Zd(q), z = B?.width ?? 0, Z = B?.height ?? 0, le = s + (m !== "center" ? "-" + m : ""), J = typeof h == "number" ? h : { top: 0, right: 0, bottom: 0, left: 0, ...h }, W = Array.isArray(b) ? b : [b], oe = W.length > 0, re = {
      padding: J,
      boundary: W.filter(G0),
      // with `strategy: 'fixed'`, this is the only way to get it to respect boundaries
      altBoundary: oe
    }, { refs: ae, floatingStyles: L, placement: ee, isPositioned: F, middlewareData: $ } = _0({
      // default to `fixed` strategy so users don't have to pick and we also avoid focus scroll issues
      strategy: "fixed",
      placement: le,
      whileElementsMounted: /* @__PURE__ */ Vl((...ve) => w0(...ve, {
        animationFrame: T === Gy.Always
      }), "whileElementsMounted"),
      elements: {
        reference: _.anchor
      },
      middleware: [
        O0({ mainAxis: d + Z, alignmentAxis: v }),
        g && R0({
          mainAxis: !0,
          crossAxis: !1,
          // Spread rather than passing `limiter: undefined`, which
          // `exactOptionalPropertyTypes` rejects for Floating UI's optional option.
          ...E === Py.Partial ? { limiter: A0() } : {},
          ...re
        }),
        g && N0({ ...re }),
        M0({
          ...re,
          apply: /* @__PURE__ */ Vl(({ elements: ve, rects: ce, availableWidth: ie, availableHeight: se }) => {
            const { width: ye, height: Ae } = ce.reference, Le = ve.floating.style;
            Le.setProperty("--radix-popper-available-width", `${ie}px`), Le.setProperty("--radix-popper-available-height", `${se}px`), Le.setProperty("--radix-popper-anchor-width", `${ye}px`), Le.setProperty("--radix-popper-anchor-height", `${Ae}px`);
          }, "apply")
        }),
        q && z0({ element: q, padding: y }),
        V_({ arrowWidth: z, arrowHeight: Z }),
        x && // `hide` detects whether the anchor (reference) is clipped, so when
        // no explicit `collisionBoundary` is set we omit `boundary` entirely
        // and fall back to Floating UI's default clipping ancestors (e.g. a
        // scrollable menu). This lets an occluded submenu hide once its anchor
        // scrolls out of view (#3237). The collision/size middlewares
        // deliberately keep the viewport-based default to avoid clamping
        // content rendered inside transformed or overflow-clipping portal
        // containers. The key is omitted rather than set to `undefined`
        // because `exactOptionalPropertyTypes` rejects the explicit value.
        D0(
          oe ? { strategy: "referenceHidden", ...re } : {
            strategy: "referenceHidden",
            padding: re.padding,
            altBoundary: re.altBoundary
          }
        )
      ]
    }), Y = _.setPlacementState;
    ct(() => (Y(ee), () => {
      Y(void 0);
    }), [ee, Y]);
    const [ge, we] = su(ee), je = Hn(w);
    ct(() => {
      F && je?.();
    }, [F, je]);
    const M = $.arrow?.x, X = $.arrow?.y, te = $.arrow?.centerOffset !== 0, [ne, be] = f.useState();
    return ct(() => {
      A && be(window.getComputedStyle(A).zIndex);
    }, [A]), /* @__PURE__ */ U.jsx(
      "div",
      {
        ref: ae.setFloating,
        "data-radix-popper-content-wrapper": "",
        style: {
          ...L,
          transform: F ? L.transform : "translate(0, -200%)",
          // keep off the page when measuring
          minWidth: "max-content",
          zIndex: ne,
          "--radix-popper-transform-origin": [
            $.transformOrigin?.x,
            $.transformOrigin?.y
          ].join(" "),
          // hide the content if using the hide middleware and should be hidden
          // set visibility to hidden and disable pointer events so the UI behaves
          // as if the PopperContent isn't there at all
          ...$.hide?.referenceHidden && {
            visibility: "hidden",
            pointerEvents: "none"
          }
        },
        dir: o.dir,
        children: /* @__PURE__ */ U.jsx(
          I_,
          {
            scope: c,
            placedSide: ge,
            placedAlign: we,
            onArrowChange: P,
            arrowX: M,
            arrowY: X,
            shouldHideArrow: te,
            children: /* @__PURE__ */ U.jsx(
              Je.div,
              {
                "data-side": ge,
                "data-align": we,
                ...C,
                ref: N,
                style: {
                  ...C.style,
                  // if the PopperContent hasn't been placed yet (not all
                  // measurements done) we prevent animations so that users'
                  // animations don't kick in too early from the wrong sides.
                  animation: F ? C.style?.animation : "none"
                }
              }
            )
          }
        )
      }
    );
  }, "PopperContent")
);
function G0(a) {
  return a !== null;
}
Vl(G0, "isNotNull");
var V_ = /* @__PURE__ */ Vl((a) => ({
  name: "transformOrigin",
  options: a,
  fn(o) {
    const { placement: i, rects: c, middlewareData: s } = o, m = s.arrow?.centerOffset !== 0, v = m ? 0 : a.arrowWidth, y = m ? 0 : a.arrowHeight, [g, b] = su(i), h = { start: "0%", center: "50%", end: "100%" }[b], E = (s.arrow?.x ?? 0) + v / 2, x = (s.arrow?.y ?? 0) + y / 2;
    let T = "", w = "";
    return g === "bottom" ? (T = m ? h : `${E}px`, w = `${-y}px`) : g === "top" ? (T = m ? h : `${E}px`, w = `${c.floating.height + y}px`) : g === "right" ? (T = `${-y}px`, w = m ? h : `${x}px`) : g === "left" && (T = `${c.floating.width + y}px`, w = m ? h : `${x}px`), { data: { x: T, y: w } };
  }
}), "transformOrigin");
function su(a) {
  const [o, i = "center"] = a.split("-");
  return [o, i];
}
Vl(su, "getSideAndAlignFromPlacement");
var Y_ = Object.defineProperty, q_ = (a, o) => Y_(a, "name", { value: o, configurable: !0 }), fm = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ q_(function(o, i) {
    const { container: c, ...s } = o, [d, m] = f.useState(!1);
    ct(() => m(!0), []);
    const v = c || d && globalThis?.document?.body;
    return v ? Da.createPortal(/* @__PURE__ */ U.jsx(Je.div, { ...s, ref: i }), v) : null;
  }, "Portal")
), X_ = Object.defineProperty, il = (a, o) => X_(a, "name", { value: o, configurable: !0 });
function I0(a, o) {
  return f.useReducer((i, c) => o[i][c] ?? i, a);
}
il(I0, "useStateMachine");
var ko = /* @__PURE__ */ il((a) => {
  const { present: o, children: i } = a, c = V0(o), s = typeof i == "function" ? i({ present: c.isPresent }) : f.Children.only(i), d = Y0(c.ref, q0(s));
  return typeof i == "function" || c.isPresent ? f.cloneElement(s, { ref: d }) : null;
}, "Presence");
function V0(a) {
  const [o, i] = f.useState(), c = f.useRef(null), s = f.useRef(a), d = f.useRef("none"), m = f.useRef(void 0), v = a ? "mounted" : "unmounted", [y, g] = I0(v, {
    mounted: {
      UNMOUNT: "unmounted",
      ANIMATION_OUT: "unmountSuspended"
    },
    unmountSuspended: {
      MOUNT: "mounted",
      ANIMATION_END: "unmounted"
    },
    unmounted: {
      MOUNT: "mounted"
    }
  });
  return f.useEffect(() => {
    y === "mounted" ? (d.current = m.current ?? Mo(c.current), m.current = void 0) : d.current = "none";
  }, [y]), ct(() => {
    const b = c.current, h = s.current;
    if (h !== a) {
      const x = d.current, T = Mo(b);
      a ? (m.current = T, g("MOUNT")) : T === "none" || b?.display === "none" ? g("UNMOUNT") : g(h && x !== T ? "ANIMATION_OUT" : "UNMOUNT"), s.current = a;
    }
  }, [a, g]), ct(() => {
    if (o) {
      let b;
      const h = o.ownerDocument.defaultView ?? window, E = /* @__PURE__ */ il((T) => {
        const C = Mo(c.current).includes(CSS.escape(T.animationName));
        if (T.target === o && C && (g("ANIMATION_END"), !s.current)) {
          const _ = o.style.animationFillMode;
          o.style.animationFillMode = "forwards", b = h.setTimeout(() => {
            o.style.animationFillMode === "forwards" && (o.style.animationFillMode = _);
          });
        }
      }, "handleAnimationEnd"), x = /* @__PURE__ */ il((T) => {
        T.target === o && (d.current = Mo(c.current));
      }, "handleAnimationStart");
      return o.addEventListener("animationstart", x), o.addEventListener("animationcancel", E), o.addEventListener("animationend", E), () => {
        h.clearTimeout(b), o.removeEventListener("animationstart", x), o.removeEventListener("animationcancel", E), o.removeEventListener("animationend", E);
      };
    } else
      g("ANIMATION_END");
  }, [o, g]), {
    isPresent: ["mounted", "unmountSuspended"].includes(y),
    ref: f.useCallback((b) => {
      if (b) {
        const h = getComputedStyle(b);
        c.current = h, m.current = Mo(h);
      } else
        c.current = null;
      i(b);
    }, [])
  };
}
il(V0, "usePresence");
function zd(a, o) {
  if (typeof a == "function")
    return a(o);
  a != null && (a.current = o);
}
il(zd, "setRef");
function Y0(...a) {
  const o = f.useRef(a);
  return o.current = a, f.useCallback((i) => {
    const c = o.current;
    let s = !1;
    const d = c.map((m) => {
      const v = zd(m, i);
      return !s && typeof v == "function" && (s = !0), v;
    });
    if (s)
      return () => {
        for (let m = 0; m < d.length; m++) {
          const v = d[m];
          typeof v == "function" ? v() : zd(c[m], null);
        }
      };
  }, []);
}
il(Y0, "useStableComposedRefs");
function Mo(a) {
  return a?.animationName || "none";
}
il(Mo, "getAnimationName");
function q0(a) {
  let o = Object.getOwnPropertyDescriptor(a.props, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning;
  return i ? a.ref : (o = Object.getOwnPropertyDescriptor(a, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning, i ? a.props.ref : a.props.ref || a.ref);
}
il(q0, "getElementRef");
var K_ = Object.defineProperty, Q_ = (a, o) => K_(a, "name", { value: o, configurable: !0 }), X0 = Object.freeze({
  // See: https://github.com/twbs/bootstrap/blob/main/scss/mixins/_visually-hidden.scss
  position: "absolute",
  border: 0,
  width: 1,
  height: 1,
  padding: 0,
  margin: -1,
  overflow: "hidden",
  clip: "rect(0, 0, 0, 0)",
  whiteSpace: "nowrap",
  wordWrap: "normal"
}), Z_ = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Q_(function(o, i) {
    return /* @__PURE__ */ U.jsx(
      Je.span,
      {
        ...o,
        ref: i,
        style: { ...X0, ...o.style }
      }
    );
  }, "VisuallyHidden")
), F_ = function(a) {
  if (typeof document > "u")
    return null;
  var o = Array.isArray(a) ? a[0] : a;
  return o.ownerDocument.body;
}, Ro = /* @__PURE__ */ new WeakMap(), Lc = /* @__PURE__ */ new WeakMap(), Hc = {}, vd = 0, K0 = function(a) {
  return a && (a.host || K0(a.parentNode));
}, $_ = function(a, o) {
  return o.map(function(i) {
    if (a.contains(i))
      return i;
    var c = K0(i);
    return c && a.contains(c) ? c : (console.error("aria-hidden", i, "in not contained inside", a, ". Doing nothing"), null);
  }).filter(function(i) {
    return !!i;
  });
}, J_ = function(a, o, i, c) {
  var s = $_(o, Array.isArray(a) ? a : [a]);
  Hc[i] || (Hc[i] = /* @__PURE__ */ new WeakMap());
  var d = Hc[i], m = [], v = /* @__PURE__ */ new Set(), y = new Set(s), g = function(h) {
    !h || v.has(h) || (v.add(h), g(h.parentNode));
  };
  s.forEach(g);
  var b = function(h) {
    !h || y.has(h) || Array.prototype.forEach.call(h.children, function(E) {
      if (v.has(E))
        b(E);
      else
        try {
          var x = E.getAttribute(c), T = x !== null && x !== "false", w = (Ro.get(E) || 0) + 1, C = (d.get(E) || 0) + 1;
          Ro.set(E, w), d.set(E, C), m.push(E), w === 1 && T && Lc.set(E, !0), C === 1 && E.setAttribute(i, "true"), T || E.setAttribute(c, "true");
        } catch (_) {
          console.error("aria-hidden: cannot operate on ", E, _);
        }
    });
  };
  return b(o), v.clear(), vd++, function() {
    m.forEach(function(h) {
      var E = Ro.get(h) - 1, x = d.get(h) - 1;
      Ro.set(h, E), d.set(h, x), E || (Lc.has(h) || h.removeAttribute(c), Lc.delete(h)), x || h.removeAttribute(i);
    }), vd--, vd || (Ro = /* @__PURE__ */ new WeakMap(), Ro = /* @__PURE__ */ new WeakMap(), Lc = /* @__PURE__ */ new WeakMap(), Hc = {});
  };
}, dm = function(a, o, i) {
  i === void 0 && (i = "data-aria-hidden");
  var c = Array.from(Array.isArray(a) ? a : [a]), s = F_(a);
  return s ? (c.push.apply(c, Array.from(s.querySelectorAll("[aria-live], script"))), J_(c, s, i, "aria-hidden")) : function() {
    return null;
  };
}, jn = function() {
  return jn = Object.assign || function(o) {
    for (var i, c = 1, s = arguments.length; c < s; c++) {
      i = arguments[c];
      for (var d in i) Object.prototype.hasOwnProperty.call(i, d) && (o[d] = i[d]);
    }
    return o;
  }, jn.apply(this, arguments);
};
function Q0(a, o) {
  var i = {};
  for (var c in a) Object.prototype.hasOwnProperty.call(a, c) && o.indexOf(c) < 0 && (i[c] = a[c]);
  if (a != null && typeof Object.getOwnPropertySymbols == "function")
    for (var s = 0, c = Object.getOwnPropertySymbols(a); s < c.length; s++)
      o.indexOf(c[s]) < 0 && Object.prototype.propertyIsEnumerable.call(a, c[s]) && (i[c[s]] = a[c[s]]);
  return i;
}
function W_(a, o, i) {
  if (i || arguments.length === 2) for (var c = 0, s = o.length, d; c < s; c++)
    (d || !(c in o)) && (d || (d = Array.prototype.slice.call(o, 0, c)), d[c] = o[c]);
  return a.concat(d || Array.prototype.slice.call(o));
}
var qc = "right-scroll-bar-position", Xc = "width-before-scroll-bar", eO = "with-scroll-bars-hidden", tO = "--removed-body-scroll-bar-size";
function pd(a, o) {
  return typeof a == "function" ? a(o) : a && (a.current = o), a;
}
function nO(a, o) {
  var i = f.useState(function() {
    return {
      // value
      value: a,
      // last callback
      callback: o,
      // "memoized" public interface
      facade: {
        get current() {
          return i.value;
        },
        set current(c) {
          var s = i.value;
          s !== c && (i.value = c, i.callback(c, s));
        }
      }
    };
  })[0];
  return i.callback = o, i.facade;
}
var lO = typeof window < "u" ? f.useLayoutEffect : f.useEffect, Iy = /* @__PURE__ */ new WeakMap();
function aO(a, o) {
  var i = nO(null, function(c) {
    return a.forEach(function(s) {
      return pd(s, c);
    });
  });
  return lO(function() {
    var c = Iy.get(i);
    if (c) {
      var s = new Set(c), d = new Set(a), m = i.current;
      s.forEach(function(v) {
        d.has(v) || pd(v, null);
      }), d.forEach(function(v) {
        s.has(v) || pd(v, m);
      });
    }
    Iy.set(i, a);
  }, [a]), i;
}
function oO(a) {
  return a;
}
function rO(a, o) {
  o === void 0 && (o = oO);
  var i = [], c = !1, s = {
    read: function() {
      if (c)
        throw new Error("Sidecar: could not `read` from an `assigned` medium. `read` could be used only with `useMedium`.");
      return i.length ? i[i.length - 1] : a;
    },
    useMedium: function(d) {
      var m = o(d, c);
      return i.push(m), function() {
        i = i.filter(function(v) {
          return v !== m;
        });
      };
    },
    assignSyncMedium: function(d) {
      for (c = !0; i.length; ) {
        var m = i;
        i = [], m.forEach(d);
      }
      i = {
        push: function(v) {
          return d(v);
        },
        filter: function() {
          return i;
        }
      };
    },
    assignMedium: function(d) {
      c = !0;
      var m = [];
      if (i.length) {
        var v = i;
        i = [], v.forEach(d), m = i;
      }
      var y = function() {
        var b = m;
        m = [], b.forEach(d);
      }, g = function() {
        return Promise.resolve().then(y);
      };
      g(), i = {
        push: function(b) {
          m.push(b), g();
        },
        filter: function(b) {
          return m = m.filter(b), i;
        }
      };
    }
  };
  return s;
}
function iO(a) {
  a === void 0 && (a = {});
  var o = rO(null);
  return o.options = jn({ async: !0, ssr: !1 }, a), o;
}
var Z0 = function(a) {
  var o = a.sideCar, i = Q0(a, ["sideCar"]);
  if (!o)
    throw new Error("Sidecar: please provide `sideCar` property to import the right car");
  var c = o.read();
  if (!c)
    throw new Error("Sidecar medium not found");
  return f.createElement(c, jn({}, i));
};
Z0.isSideCarExport = !0;
function cO(a, o) {
  return a.useMedium(o), Z0;
}
var F0 = iO(), hd = function() {
}, fu = f.forwardRef(function(a, o) {
  var i = f.useRef(null), c = f.useState({
    onScrollCapture: hd,
    onWheelCapture: hd,
    onTouchMoveCapture: hd
  }), s = c[0], d = c[1], m = a.forwardProps, v = a.children, y = a.className, g = a.removeScrollBar, b = a.enabled, h = a.shards, E = a.sideCar, x = a.noRelative, T = a.noIsolation, w = a.inert, C = a.allowPinchZoom, _ = a.as, A = _ === void 0 ? "div" : _, R = a.gapMode, N = Q0(a, ["forwardProps", "children", "className", "removeScrollBar", "enabled", "shards", "sideCar", "noRelative", "noIsolation", "inert", "allowPinchZoom", "as", "gapMode"]), q = E, P = aO([i, o]), B = jn(jn({}, N), s);
  return f.createElement(
    f.Fragment,
    null,
    b && f.createElement(q, { sideCar: F0, removeScrollBar: g, shards: h, noRelative: x, noIsolation: T, inert: w, setCallbacks: d, allowPinchZoom: !!C, lockRef: i, gapMode: R }),
    m ? f.cloneElement(f.Children.only(v), jn(jn({}, B), { ref: P })) : f.createElement(A, jn({}, B, { className: y, ref: P }), v)
  );
});
fu.defaultProps = {
  enabled: !0,
  removeScrollBar: !0,
  inert: !1
};
fu.classNames = {
  fullWidth: Xc,
  zeroRight: qc
};
var uO = function() {
  if (typeof __webpack_nonce__ < "u")
    return __webpack_nonce__;
};
function sO() {
  if (!document)
    return null;
  var a = document.createElement("style");
  a.type = "text/css";
  var o = uO();
  return o && a.setAttribute("nonce", o), a;
}
function fO(a, o) {
  a.styleSheet ? a.styleSheet.cssText = o : a.appendChild(document.createTextNode(o));
}
function dO(a) {
  var o = document.head || document.getElementsByTagName("head")[0];
  o.appendChild(a);
}
var mO = function() {
  var a = 0, o = null;
  return {
    add: function(i) {
      a == 0 && (o = sO()) && (fO(o, i), dO(o)), a++;
    },
    remove: function() {
      a--, !a && o && (o.parentNode && o.parentNode.removeChild(o), o = null);
    }
  };
}, vO = function() {
  var a = mO();
  return function(o, i) {
    f.useEffect(function() {
      return a.add(o), function() {
        a.remove();
      };
    }, [o && i]);
  };
}, $0 = function() {
  var a = vO(), o = function(i) {
    var c = i.styles, s = i.dynamic;
    return a(c, s), null;
  };
  return o;
}, pO = {
  left: 0,
  top: 0,
  right: 0,
  gap: 0
}, gd = function(a) {
  return parseInt(a || "", 10) || 0;
}, hO = function(a) {
  var o = window.getComputedStyle(document.body), i = o[a === "padding" ? "paddingLeft" : "marginLeft"], c = o[a === "padding" ? "paddingTop" : "marginTop"], s = o[a === "padding" ? "paddingRight" : "marginRight"];
  return [gd(i), gd(c), gd(s)];
}, gO = function(a) {
  if (a === void 0 && (a = "margin"), typeof window > "u")
    return pO;
  var o = hO(a), i = document.documentElement.clientWidth, c = window.innerWidth;
  return {
    left: o[0],
    top: o[1],
    right: o[2],
    gap: Math.max(0, c - i + o[2] - o[0])
  };
}, yO = $0(), zo = "data-scroll-locked", bO = function(a, o, i, c) {
  var s = a.left, d = a.top, m = a.right, v = a.gap;
  return i === void 0 && (i = "margin"), `
  .`.concat(eO, ` {
   overflow: hidden `).concat(c, `;
   padding-right: `).concat(v, "px ").concat(c, `;
  }
  body[`).concat(zo, `] {
    overflow: hidden `).concat(c, `;
    overscroll-behavior: contain;
    `).concat([
    o && "position: relative ".concat(c, ";"),
    i === "margin" && `
    padding-left: `.concat(s, `px;
    padding-top: `).concat(d, `px;
    padding-right: `).concat(m, `px;
    margin-left:0;
    margin-top:0;
    margin-right: `).concat(v, "px ").concat(c, `;
    `),
    i === "padding" && "padding-right: ".concat(v, "px ").concat(c, ";")
  ].filter(Boolean).join(""), `
  }
  
  .`).concat(qc, ` {
    right: `).concat(v, "px ").concat(c, `;
  }
  
  .`).concat(Xc, ` {
    margin-right: `).concat(v, "px ").concat(c, `;
  }
  
  .`).concat(qc, " .").concat(qc, ` {
    right: 0 `).concat(c, `;
  }
  
  .`).concat(Xc, " .").concat(Xc, ` {
    margin-right: 0 `).concat(c, `;
  }
  
  body[`).concat(zo, `] {
    `).concat(tO, ": ").concat(v, `px;
  }
`);
}, Vy = function() {
  var a = parseInt(document.body.getAttribute(zo) || "0", 10);
  return isFinite(a) ? a : 0;
}, SO = function() {
  f.useEffect(function() {
    return document.body.setAttribute(zo, (Vy() + 1).toString()), function() {
      var a = Vy() - 1;
      a <= 0 ? document.body.removeAttribute(zo) : document.body.setAttribute(zo, a.toString());
    };
  }, []);
}, EO = function(a) {
  var o = a.noRelative, i = a.noImportant, c = a.gapMode, s = c === void 0 ? "margin" : c;
  SO();
  var d = f.useMemo(function() {
    return gO(s);
  }, [s]);
  return f.createElement(yO, { styles: bO(d, !o, s, i ? "" : "!important") });
}, Ud = !1;
if (typeof window < "u")
  try {
    var Bc = Object.defineProperty({}, "passive", {
      get: function() {
        return Ud = !0, !0;
      }
    });
    window.addEventListener("test", Bc, Bc), window.removeEventListener("test", Bc, Bc);
  } catch {
    Ud = !1;
  }
var Ao = Ud ? { passive: !1 } : !1, CO = function(a) {
  return a.tagName === "TEXTAREA";
}, J0 = function(a, o) {
  if (!(a instanceof Element))
    return !1;
  var i = window.getComputedStyle(a);
  return (
    // not-not-scrollable
    i[o] !== "hidden" && // contains scroll inside self
    !(i.overflowY === i.overflowX && !CO(a) && i[o] === "visible")
  );
}, xO = function(a) {
  return J0(a, "overflowY");
}, wO = function(a) {
  return J0(a, "overflowX");
}, Yy = function(a, o) {
  var i = o.ownerDocument, c = o;
  do {
    typeof ShadowRoot < "u" && c instanceof ShadowRoot && (c = c.host);
    var s = W0(a, c);
    if (s) {
      var d = eS(a, c), m = d[1], v = d[2];
      if (m > v)
        return !0;
    }
    c = c.parentNode;
  } while (c && c !== i.body);
  return !1;
}, TO = function(a) {
  var o = a.scrollTop, i = a.scrollHeight, c = a.clientHeight;
  return [
    o,
    i,
    c
  ];
}, _O = function(a) {
  var o = a.scrollLeft, i = a.scrollWidth, c = a.clientWidth;
  return [
    o,
    i,
    c
  ];
}, W0 = function(a, o) {
  return a === "v" ? xO(o) : wO(o);
}, eS = function(a, o) {
  return a === "v" ? TO(o) : _O(o);
}, OO = function(a, o) {
  return a === "h" && o === "rtl" ? -1 : 1;
}, RO = function(a, o, i, c, s) {
  var d = OO(a, window.getComputedStyle(o).direction), m = d * c, v = i.target, y = o.contains(v), g = !1, b = m > 0, h = 0, E = 0;
  do {
    if (!v)
      break;
    var x = eS(a, v), T = x[0], w = x[1], C = x[2], _ = w - C - d * T;
    (T || _) && W0(a, v) && (h += _, E += T);
    var A = v.parentNode;
    v = A && A.nodeType === Node.DOCUMENT_FRAGMENT_NODE ? A.host : A;
  } while (
    // portaled content
    !y && v !== document.body || // self content
    y && (o.contains(v) || o === v)
  );
  return (b && Math.abs(h) < 1 || !b && Math.abs(E) < 1) && (g = !0), g;
}, kc = function(a) {
  return "changedTouches" in a ? [a.changedTouches[0].clientX, a.changedTouches[0].clientY] : [0, 0];
}, qy = function(a) {
  return [a.deltaX, a.deltaY];
}, Xy = function(a) {
  return a && "current" in a ? a.current : a;
}, AO = function(a, o) {
  return a[0] === o[0] && a[1] === o[1];
}, NO = function(a) {
  return `
  .block-interactivity-`.concat(a, ` {pointer-events: none;}
  .allow-interactivity-`).concat(a, ` {pointer-events: all;}
`);
}, MO = 0, No = [];
function DO(a) {
  var o = f.useRef([]), i = f.useRef([0, 0]), c = f.useRef(), s = f.useState(MO++)[0], d = f.useState($0)[0], m = f.useRef(a);
  f.useEffect(function() {
    m.current = a;
  }, [a]), f.useEffect(function() {
    if (a.inert) {
      document.body.classList.add("block-interactivity-".concat(s));
      var w = W_([a.lockRef.current], (a.shards || []).map(Xy), !0).filter(Boolean);
      return w.forEach(function(C) {
        return C.classList.add("allow-interactivity-".concat(s));
      }), function() {
        document.body.classList.remove("block-interactivity-".concat(s)), w.forEach(function(C) {
          return C.classList.remove("allow-interactivity-".concat(s));
        });
      };
    }
  }, [a.inert, a.lockRef.current, a.shards]);
  var v = f.useCallback(function(w, C) {
    if ("touches" in w && w.touches.length === 2 || w.type === "wheel" && w.ctrlKey)
      return !m.current.allowPinchZoom;
    var _ = kc(w), A = i.current, R = "deltaX" in w ? w.deltaX : A[0] - _[0], N = "deltaY" in w ? w.deltaY : A[1] - _[1], q, P = w.target, B = Math.abs(R) > Math.abs(N) ? "h" : "v";
    if ("touches" in w && B === "h" && P.type === "range")
      return !1;
    var z = window.getSelection(), Z = z && z.anchorNode, le = Z ? Z === P || Z.contains(P) : !1;
    if (le)
      return !1;
    var J = Yy(B, P);
    if (!J)
      return !0;
    if (J ? q = B : (q = B === "v" ? "h" : "v", J = Yy(B, P)), !J)
      return !1;
    if (!c.current && "changedTouches" in w && (R || N) && (c.current = q), !q)
      return !0;
    var W = c.current || q;
    return RO(W, C, w, W === "h" ? R : N);
  }, []), y = f.useCallback(function(w) {
    var C = w;
    if (!(!No.length || No[No.length - 1] !== d)) {
      var _ = "deltaY" in C ? qy(C) : kc(C), A = o.current.filter(function(q) {
        return q.name === C.type && (q.target === C.target || C.target === q.shadowParent) && AO(q.delta, _);
      })[0];
      if (A && A.should) {
        C.cancelable && C.preventDefault();
        return;
      }
      if (!A) {
        var R = (m.current.shards || []).map(Xy).filter(Boolean).filter(function(q) {
          return q.contains(C.target);
        }), N = R.length > 0 ? v(C, R[0]) : !m.current.noIsolation;
        N && C.cancelable && C.preventDefault();
      }
    }
  }, []), g = f.useCallback(function(w, C, _, A) {
    var R = { name: w, delta: C, target: _, should: A, shadowParent: zO(_) };
    o.current.push(R), setTimeout(function() {
      o.current = o.current.filter(function(N) {
        return N !== R;
      });
    }, 1);
  }, []), b = f.useCallback(function(w) {
    i.current = kc(w), c.current = void 0;
  }, []), h = f.useCallback(function(w) {
    g(w.type, qy(w), w.target, v(w, a.lockRef.current));
  }, []), E = f.useCallback(function(w) {
    g(w.type, kc(w), w.target, v(w, a.lockRef.current));
  }, []);
  f.useEffect(function() {
    return No.push(d), a.setCallbacks({
      onScrollCapture: h,
      onWheelCapture: h,
      onTouchMoveCapture: E
    }), document.addEventListener("wheel", y, Ao), document.addEventListener("touchmove", y, Ao), document.addEventListener("touchstart", b, Ao), function() {
      No = No.filter(function(w) {
        return w !== d;
      }), document.removeEventListener("wheel", y, Ao), document.removeEventListener("touchmove", y, Ao), document.removeEventListener("touchstart", b, Ao);
    };
  }, []);
  var x = a.removeScrollBar, T = a.inert;
  return f.createElement(
    f.Fragment,
    null,
    T ? f.createElement(d, { styles: NO(s) }) : null,
    x ? f.createElement(EO, { noRelative: a.noRelative, gapMode: a.gapMode }) : null
  );
}
function zO(a) {
  for (var o = null; a !== null; )
    a instanceof ShadowRoot && (o = a.host, a = a.host), a = a.parentNode;
  return o;
}
const UO = cO(F0, DO);
var du = f.forwardRef(function(a, o) {
  return f.createElement(fu, jn({}, a, { ref: o, sideCar: UO }));
});
du.classNames = fu.classNames;
var jO = Object.defineProperty, Ye = (a, o) => jO(a, "name", { value: o, configurable: !0 }), Ky = {
  ItemAligned: "item-aligned",
  Popper: "popper"
}, LO = {
  RTL: "rtl"
}, HO = [" ", "Enter", "ArrowUp", "ArrowDown"], BO = [" ", "Enter"], jo = "Select", [mu, mm, kO] = /* @__PURE__ */ Xb(jo), [za, JM] = /* @__PURE__ */ Jl(jo, [
  kO,
  uu
]), vm = uu(), [PO, ea] = za(jo), [GO, IO] = za(jo);
function tS(a) {
  const {
    __scopeSelect: o,
    children: i,
    open: c,
    defaultOpen: s,
    onOpenChange: d,
    value: m,
    defaultValue: v,
    onValueChange: y,
    dir: g,
    name: b,
    autoComplete: h,
    disabled: E,
    required: x,
    form: T,
    // @ts-expect-error internal render prop used by `Select` to compose its default parts
    internal_do_not_use_render: w
  } = a, C = vm(o), [_, A] = f.useState(null), [R, N] = f.useState(null), [q, P] = f.useState(!1), B = Jb(g), [z, Z] = Uo({
    prop: c,
    defaultProp: s ?? !1,
    onChange: d,
    caller: jo
  }), [le, J] = Uo({
    prop: m,
    defaultProp: v,
    onChange: y,
    caller: jo
  }), W = f.useRef(null), oe = f.useRef(!1), [re, ae] = f.useState(null), L = /* @__PURE__ */ Ye((te) => {
    ae({
      value: te,
      hasConsumerStoppedPropagation: oe.current
    }), J(te);
  }, "handleUserSelect"), ee = f.useRef(le);
  f.useEffect(() => {
    const te = T ? _?.ownerDocument.getElementById(T) : _?.form;
    if (te instanceof HTMLFormElement) {
      const ne = /* @__PURE__ */ Ye(() => J(ee.current), "reset");
      return te.addEventListener("reset", ne), () => te.removeEventListener("reset", ne);
    }
  }, [T, _, J]);
  const F = _ ? !!T || !!_.closest("form") : !0, [$, Y] = f.useState(/* @__PURE__ */ new Set()), ge = Oa(), we = Array.from($).map((te) => te.props.value).join(";"), je = f.useCallback((te) => {
    Y((ne) => new Set(ne).add(te));
  }, []), M = f.useCallback((te) => {
    Y((ne) => {
      const be = new Set(ne);
      return be.delete(te), be;
    });
  }, []), X = {
    required: x,
    trigger: _,
    onTriggerChange: A,
    valueNode: R,
    onValueNodeChange: N,
    valueNodeHasChildren: q,
    onValueNodeHasChildrenChange: P,
    contentId: ge,
    value: le,
    onValueChange: J,
    hasConsumerStoppedPropagationRef: oe,
    userSelection: re,
    onUserSelect: L,
    open: z,
    onOpenChange: Z,
    dir: B,
    triggerPointerDownPosRef: W,
    disabled: E,
    name: b,
    autoComplete: h,
    form: T,
    nativeOptions: $,
    nativeSelectKey: we,
    isFormControl: F
  };
  return /* @__PURE__ */ U.jsx(H0, { ...C, children: /* @__PURE__ */ U.jsx(PO, { scope: o, ...X, children: /* @__PURE__ */ U.jsx(mu.Provider, { scope: o, children: /* @__PURE__ */ U.jsx(
    GO,
    {
      scope: o,
      onNativeOptionAdd: je,
      onNativeOptionRemove: M,
      children: aS(w) ? w(X) : i
    }
  ) }) }) });
}
Ye(tS, "SelectProvider");
var VO = /* @__PURE__ */ Ye((a) => {
  const { __scopeSelect: o, children: i, ...c } = a;
  return /* @__PURE__ */ U.jsx(
    tS,
    {
      __scopeSelect: o,
      ...c,
      internal_do_not_use_render: ({ isFormControl: s }) => /* @__PURE__ */ U.jsxs(U.Fragment, { children: [
        i,
        s ? /* @__PURE__ */ U.jsx(
          vR,
          {
            __scopeSelect: o
          }
        ) : null
      ] })
    }
  );
}, "Select"), YO = "SelectTrigger", qO = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, disabled: s = !1, ...d } = o, m = vm(c), v = ea(YO, c), y = v.disabled || s, g = Ze(i, v.onTriggerChange), b = mm(c), h = f.useRef("touch"), [E, x, T] = pm((C) => {
      const _ = b().filter((N) => !N.disabled), A = _.find((N) => N.value === v.value), R = hm(_, C, A);
      R !== void 0 && v.onUserSelect(R.value);
    }), w = /* @__PURE__ */ Ye((C) => {
      y || (v.onOpenChange(!0), T()), C && (v.triggerPointerDownPosRef.current = {
        x: Math.round(C.pageX),
        y: Math.round(C.pageY)
      });
    }, "handleOpen");
    return /* @__PURE__ */ U.jsx(B0, { asChild: !0, ...m, children: /* @__PURE__ */ U.jsx(
      Je.button,
      {
        type: "button",
        role: "combobox",
        "aria-controls": v.open ? v.contentId : void 0,
        "aria-expanded": v.open,
        "aria-required": v.required,
        "aria-autocomplete": "none",
        dir: v.dir,
        "data-state": v.open ? "open" : "closed",
        disabled: y,
        "data-disabled": y ? "" : void 0,
        "data-placeholder": Kr(v.value) ? "" : void 0,
        ...d,
        ref: g,
        onClick: Pe(d.onClick, (C) => {
          C.currentTarget.focus(), h.current !== "mouse" && w(C);
        }),
        onPointerDown: Pe(d.onPointerDown, (C) => {
          h.current = C.pointerType;
          const _ = C.target;
          _.hasPointerCapture(C.pointerId) && _.releasePointerCapture(C.pointerId), C.button === 0 && C.ctrlKey === !1 && C.pointerType === "mouse" && (w(C), C.preventDefault());
        }),
        onKeyDown: Pe(d.onKeyDown, (C) => {
          const _ = E.current !== "";
          !(C.ctrlKey || C.altKey || C.metaKey) && C.key.length === 1 && (v.hasConsumerStoppedPropagationRef.current = C.isPropagationStopped(), x(C.key)), !(_ && C.key === " ") && HO.includes(C.key) && (w(), C.preventDefault());
        })
      }
    ) });
  }, "SelectTrigger")
), XO = "SelectValue", KO = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, className: s, style: d, children: m, placeholder: v = "", ...y } = o, g = ea(XO, c), { onValueNodeHasChildrenChange: b } = g, h = m !== void 0, E = Ze(i, g.onValueNodeChange);
    ct(() => {
      b(h);
    }, [b, h]);
    const x = Kr(g.value);
    return /* @__PURE__ */ U.jsx(
      Je.span,
      {
        ...y,
        asChild: x ? !1 : y.asChild,
        ref: E,
        style: { pointerEvents: "none" },
        children: /* @__PURE__ */ U.jsx(f.Fragment, { children: x ? v : m }, x ? "placeholder" : "value")
      }
    );
  }, "SelectValue")
), QO = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, children: s, ...d } = o;
    return /* @__PURE__ */ U.jsx(Je.span, { "aria-hidden": !0, ...d, ref: i, children: s || "▼" });
  }, "SelectIcon")
), ZO = "SelectPortal", [FO, $O] = za(ZO, {
  forceMount: void 0
}), JO = /* @__PURE__ */ Ye((a) => {
  const { __scopeSelect: o, forceMount: i, ...c } = a;
  return /* @__PURE__ */ U.jsx(FO, { scope: a.__scopeSelect, forceMount: i, children: /* @__PURE__ */ U.jsx(fm, { asChild: !0, ...c }) });
}, "SelectPortal"), Na = "SelectContent", WO = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const c = $O(Na, o.__scopeSelect), { forceMount: s = c.forceMount, ...d } = o, m = ea(Na, o.__scopeSelect), [v, y] = f.useState();
    return ct(() => {
      y(new DocumentFragment());
    }, []), /* @__PURE__ */ U.jsx(ko, { present: s || m.open, children: ({ present: g }) => g ? /* @__PURE__ */ U.jsx(nR, { ...d, ref: i }) : /* @__PURE__ */ U.jsx(eR, { ...d, fragment: v }) });
  }, "SelectContent")
), eR = /* @__PURE__ */ f.forwardRef(/* @__PURE__ */ Ye(function(o, i) {
  const { __scopeSelect: c, children: s, fragment: d } = o;
  return d ? Da.createPortal(
    /* @__PURE__ */ U.jsx(nS, { scope: c, children: /* @__PURE__ */ U.jsx(mu.Slot, { scope: c, children: /* @__PURE__ */ U.jsx("div", { ref: i, children: s }) }) }),
    d
  ) : null;
}, "SelectContentFragment")), bn = 10, [nS, vu] = za(Na), tR = /* @__PURE__ */ Yl("SelectContent.RemoveScroll"), nR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c } = o, {
      position: s = Ky.ItemAligned,
      onCloseAutoFocus: d,
      onEscapeKeyDown: m,
      onPointerDownOutside: v,
      //
      // PopperContent props
      side: y,
      sideOffset: g,
      align: b,
      alignOffset: h,
      arrowPadding: E,
      collisionBoundary: x,
      collisionPadding: T,
      sticky: w,
      hideWhenDetached: C,
      avoidCollisions: _,
      //
      ...A
    } = o, R = ea(Na, c), [N, q] = f.useState(null), [P, B] = f.useState(null), z = Ze(i, q), [Z, le] = f.useState(null), [J, W] = f.useState(
      null
    ), oe = mm(c), [re, ae] = f.useState(!1), L = f.useRef(!1), ee = f.useRef(!1), F = f.useRef(!1);
    f.useEffect(() => {
      if (N) return dm(N);
    }, [N]), lu();
    const $ = f.useCallback(
      (ce) => {
        const [ie, ...se] = oe().map((Le) => Le.ref.current), [ye] = se.slice(-1), Ae = document.activeElement;
        for (const Le of ce)
          if (Le === Ae || (Le?.scrollIntoView({ block: "nearest" }), Le === ie && P && (P.scrollTop = 0), Le === ye && P && (P.scrollTop = P.scrollHeight), Le?.focus(), document.activeElement !== Ae)) return;
      },
      [oe, P]
    ), Y = f.useCallback(
      () => $([Z, N]),
      [$, Z, N]
    );
    f.useEffect(() => {
      re && Y();
    }, [re, Y]);
    const { onOpenChange: ge, triggerPointerDownPosRef: we } = R;
    f.useEffect(() => {
      if (N) {
        let ce = { x: 0, y: 0 };
        const ie = /* @__PURE__ */ Ye((ye) => {
          ce = {
            x: Math.abs(Math.round(ye.pageX) - (we.current?.x ?? 0)),
            y: Math.abs(Math.round(ye.pageY) - (we.current?.y ?? 0))
          };
        }, "handlePointerMove"), se = /* @__PURE__ */ Ye((ye) => {
          ce.x <= 10 && ce.y <= 10 ? ye.preventDefault() : ye.composedPath().includes(N) || ge(!1), document.removeEventListener("pointermove", ie), we.current = null;
        }, "handlePointerUp");
        return we.current !== null && (document.addEventListener("pointermove", ie), document.addEventListener("pointerup", se, { capture: !0, once: !0 })), () => {
          document.removeEventListener("pointermove", ie), document.removeEventListener("pointerup", se, { capture: !0 });
        };
      }
    }, [N, ge, we]), f.useEffect(() => {
      const ce = /* @__PURE__ */ Ye(() => ge(!1), "close");
      return window.addEventListener("blur", ce), window.addEventListener("resize", ce), () => {
        window.removeEventListener("blur", ce), window.removeEventListener("resize", ce);
      };
    }, [ge]);
    const [je, M] = pm((ce) => {
      const ie = oe().filter((Ae) => !Ae.disabled), se = ie.find((Ae) => Ae.ref.current === document.activeElement), ye = hm(ie, ce, se);
      ye && setTimeout(() => ye.ref.current?.focus());
    }), X = f.useCallback(
      (ce, ie, se) => {
        const ye = !ee.current;
        ye && (ee.current = !0);
        const Ae = !L.current && !se;
        R.value !== void 0 && R.value === ie || Ae ? (le(ce), Ae && (L.current = !0)) : ye && le(ce);
      },
      [R.value]
    ), te = f.useCallback(() => N?.focus(), [N]), ne = f.useCallback(
      (ce, ie, se) => {
        if (!ce) return;
        const ye = !F.current;
        ye && (F.current = !0);
        const Ae = !L.current && !se;
        (R.value !== void 0 && R.value === ie || Ae || ye) && W(ce);
      },
      [R.value]
    ), be = s === Ky.Popper ? Qy : lR, ve = be === Qy ? {
      side: y,
      sideOffset: g,
      align: b,
      alignOffset: h,
      arrowPadding: E,
      collisionBoundary: x,
      collisionPadding: T,
      sticky: w,
      hideWhenDetached: C,
      avoidCollisions: _
    } : {};
    return /* @__PURE__ */ U.jsx(
      nS,
      {
        scope: c,
        content: N,
        viewport: P,
        onViewportChange: B,
        itemRefCallback: X,
        selectedItem: Z,
        onItemLeave: te,
        itemTextRefCallback: ne,
        focusSelectedItem: Y,
        selectedItemText: J,
        position: s,
        isPositioned: re,
        searchRef: je,
        children: /* @__PURE__ */ U.jsx(du, { as: tR, allowPinchZoom: !0, children: /* @__PURE__ */ U.jsx(
          l0,
          {
            asChild: !0,
            trapped: R.open,
            onMountAutoFocus: (ce) => {
              ce.preventDefault();
            },
            onUnmountAutoFocus: Pe(d, (ce) => {
              R.trigger?.focus({ preventScroll: !0 }), ce.preventDefault();
            }),
            children: /* @__PURE__ */ U.jsx(
              tm,
              {
                asChild: !0,
                disableOutsidePointerEvents: !0,
                onEscapeKeyDown: m,
                onPointerDownOutside: v,
                onFocusOutside: (ce) => ce.preventDefault(),
                onDismiss: () => R.onOpenChange(!1),
                children: /* @__PURE__ */ U.jsx(
                  be,
                  {
                    role: "listbox",
                    id: R.contentId,
                    "data-state": R.open ? "open" : "closed",
                    dir: R.dir,
                    onContextMenu: (ce) => ce.preventDefault(),
                    ...A,
                    ...ve,
                    onPlaced: () => ae(!0),
                    ref: z,
                    style: {
                      // flex layout so we can place the scroll buttons properly
                      display: "flex",
                      flexDirection: "column",
                      // reset the outline by default as the content MAY get focused
                      outline: "none",
                      ...A.style
                    },
                    onKeyDown: Pe(A.onKeyDown, (ce) => {
                      const ie = ce.ctrlKey || ce.altKey || ce.metaKey;
                      if (ce.key === "Tab" && ce.preventDefault(), !ie && ce.key.length === 1 && M(ce.key), ["ArrowUp", "ArrowDown", "Home", "End"].includes(ce.key)) {
                        let ye = oe().filter((Ae) => !Ae.disabled).map((Ae) => Ae.ref.current);
                        if (["ArrowUp", "End"].includes(ce.key) && (ye = ye.slice().reverse()), ["ArrowUp", "ArrowDown"].includes(ce.key)) {
                          const Ae = ce.target, Le = ye.indexOf(Ae);
                          ye = ye.slice(Le + 1);
                        }
                        setTimeout(() => $(ye)), ce.preventDefault();
                      }
                    })
                  }
                )
              }
            )
          }
        ) })
      }
    );
  }, "SelectContentImpl")
), lR = /* @__PURE__ */ f.forwardRef(/* @__PURE__ */ Ye(function(o, i) {
  const { __scopeSelect: c, onPlaced: s, ...d } = o, m = ea(Na, c), v = vu(Na, c), [y, g] = f.useState(null), [b, h] = f.useState(null), E = Ze(i, h), x = mm(c), T = f.useRef(!1), w = f.useRef(!0), { viewport: C, selectedItem: _, selectedItemText: A, focusSelectedItem: R } = v, N = f.useCallback(() => {
    if (m.trigger && m.valueNode && y && b && C && _ && A) {
      const z = m.trigger.getBoundingClientRect(), Z = b.getBoundingClientRect(), le = m.valueNode.getBoundingClientRect(), J = A.getBoundingClientRect();
      if (m.dir !== LO.RTL) {
        const se = J.left - Z.left, ye = le.left - se, Ae = z.left - ye, Le = z.width + Ae, zt = Math.max(Le, Z.width), tt = window.innerWidth - bn, Be = Td(ye, [
          bn,
          // Prevents the content from going off the starting edge of the
          // viewport. It may still go off the ending edge, but this can be
          // controlled by the user since they may want to manage overflow in a
          // specific way.
          // https://github.com/radix-ui/primitives/issues/2049
          Math.max(bn, tt - zt)
        ]);
        y.style.minWidth = Le + "px", y.style.left = Be + "px";
      } else {
        const se = Z.right - J.right, ye = window.innerWidth - le.right - se, Ae = window.innerWidth - z.right - ye, Le = z.width + Ae, zt = Math.max(Le, Z.width), tt = window.innerWidth - bn, Be = Td(ye, [
          bn,
          Math.max(bn, tt - zt)
        ]);
        y.style.minWidth = Le + "px", y.style.right = Be + "px";
      }
      const W = x(), oe = window.innerHeight - bn * 2, re = C.scrollHeight, ae = window.getComputedStyle(b), L = parseInt(ae.borderTopWidth, 10), ee = parseInt(ae.paddingTop, 10), F = parseInt(ae.borderBottomWidth, 10), $ = parseInt(ae.paddingBottom, 10), Y = L + ee + re + $ + F, ge = Math.min(_.offsetHeight * 5, Y), we = window.getComputedStyle(C), je = parseInt(we.paddingTop, 10), M = parseInt(we.paddingBottom, 10), X = z.top + z.height / 2 - bn, te = oe - X, ne = _.offsetHeight / 2, be = _.offsetTop + ne, ve = L + ee + be, ce = Y - ve;
      if (ve <= X) {
        const se = W.length > 0 && _ === W[W.length - 1].ref.current;
        y.style.bottom = "0px";
        const ye = b.clientHeight - C.offsetTop - C.offsetHeight, Ae = Math.max(
          te,
          ne + // viewport might have padding bottom, include it to avoid a scrollable viewport
          (se ? M : 0) + ye + F
        ), Le = ve + Ae;
        y.style.height = Le + "px";
      } else {
        const se = W.length > 0 && _ === W[0].ref.current;
        y.style.top = "0px";
        const Ae = Math.max(
          X,
          L + C.offsetTop + // viewport might have padding top, include it to avoid a scrollable viewport
          (se ? je : 0) + ne
        ) + ce;
        y.style.height = Ae + "px", C.scrollTop = ve - X + C.offsetTop;
      }
      y.style.margin = `${bn}px 0`, y.style.minHeight = ge + "px", y.style.maxHeight = oe + "px", s?.(), requestAnimationFrame(() => T.current = !0);
    }
  }, [
    x,
    m.trigger,
    m.valueNode,
    y,
    b,
    C,
    _,
    A,
    m.dir,
    s
  ]);
  ct(() => N(), [N]);
  const [q, P] = f.useState();
  ct(() => {
    b && P(window.getComputedStyle(b).zIndex);
  }, [b]);
  const B = f.useCallback(
    (z) => {
      z && w.current === !0 && (N(), R?.(), w.current = !1);
    },
    [N, R]
  );
  return /* @__PURE__ */ U.jsx(
    aR,
    {
      scope: c,
      contentWrapper: y,
      shouldExpandOnScrollRef: T,
      onScrollButtonChange: B,
      children: /* @__PURE__ */ U.jsx(
        "div",
        {
          ref: g,
          style: {
            display: "flex",
            flexDirection: "column",
            position: "fixed",
            zIndex: q
          },
          children: /* @__PURE__ */ U.jsx(
            Je.div,
            {
              ...d,
              ref: E,
              style: {
                // When we get the height of the content, it includes borders. If we were to set
                // the height without having `boxSizing: 'border-box'` it would be too big.
                boxSizing: "border-box",
                // We need to ensure the content doesn't get taller than the wrapper
                maxHeight: "100%",
                ...d.style
              }
            }
          )
        }
      )
    }
  );
}, "SelectItemAlignedPosition")), Qy = /* @__PURE__ */ f.forwardRef(/* @__PURE__ */ Ye(function(o, i) {
  const {
    __scopeSelect: c,
    align: s = "start",
    collisionPadding: d = bn,
    ...m
  } = o, v = vm(c);
  return /* @__PURE__ */ U.jsx(
    P0,
    {
      ...v,
      ...m,
      ref: i,
      align: s,
      collisionPadding: d,
      style: {
        // Ensure border-box for floating-ui calculations
        boxSizing: "border-box",
        ...m.style,
        "--radix-select-content-transform-origin": "var(--radix-popper-transform-origin)",
        "--radix-select-content-available-width": "var(--radix-popper-available-width)",
        "--radix-select-content-available-height": "var(--radix-popper-available-height)",
        "--radix-select-trigger-width": "var(--radix-popper-anchor-width)",
        "--radix-select-trigger-height": "var(--radix-popper-anchor-height)"
      }
    }
  );
}, "SelectPopperPosition")), [aR, oR] = za(Na, {}), Zy = "SelectViewport", rR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, nonce: s, ...d } = o, m = vu(Zy, c), v = oR(Zy, c), y = Ze(i, m.onViewportChange), g = f.useRef(0);
    return /* @__PURE__ */ U.jsxs(U.Fragment, { children: [
      /* @__PURE__ */ U.jsx(
        "style",
        {
          dangerouslySetInnerHTML: {
            __html: "[data-radix-select-viewport]{scrollbar-width:none;-ms-overflow-style:none;-webkit-overflow-scrolling:touch;}[data-radix-select-viewport]::-webkit-scrollbar{display:none}"
          },
          nonce: s
        }
      ),
      /* @__PURE__ */ U.jsx(mu.Slot, { scope: c, children: /* @__PURE__ */ U.jsx(
        Je.div,
        {
          "data-radix-select-viewport": "",
          role: "presentation",
          ...d,
          ref: y,
          style: {
            // we use position: 'relative' here on the `viewport` so that when we call
            // `selectedItem.offsetTop` in calculations, the offset is relative to the viewport
            // (independent of the scrollUpButton).
            position: "relative",
            flex: 1,
            // Viewport should only be scrollable in the vertical direction.
            // This won't work in vertical writing modes, so we'll need to
            // revisit this if/when that is supported
            // https://developer.chrome.com/blog/vertical-form-controls
            overflow: "hidden auto",
            ...d.style
          },
          onScroll: Pe(d.onScroll, (b) => {
            const h = b.currentTarget, { contentWrapper: E, shouldExpandOnScrollRef: x } = v;
            if (x?.current && E) {
              const T = Math.abs(g.current - h.scrollTop);
              if (T > 0) {
                const w = window.innerHeight - bn * 2, C = parseFloat(E.style.minHeight), _ = parseFloat(E.style.height), A = Math.max(C, _);
                if (A < w) {
                  const R = A + T, N = Math.min(w, R), q = R - N;
                  E.style.height = N + "px", E.style.bottom === "0px" && (h.scrollTop = q > 0 ? q : 0, E.style.justifyContent = "flex-end");
                }
              }
            }
            g.current = h.scrollTop;
          })
        }
      ) })
    ] });
  }, "SelectViewport")
), iR = "SelectGroup", [WM, eD] = za(iR), jd = "SelectItem", [cR, lS] = za(jd), uR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const {
      __scopeSelect: c,
      value: s,
      disabled: d = !1,
      textValue: m,
      ...v
    } = o, y = ea(jd, c), g = vu(jd, c), b = y.value === s, [h, E] = f.useState(m ?? ""), [x, T] = f.useState(!1), w = Hn(
      (N) => g.itemRefCallback?.(N, s, d)
    ), C = Ze(i, w), _ = Oa(), A = f.useRef("touch");
    function R(N) {
      y.hasConsumerStoppedPropagationRef.current = N.isPropagationStopped(), y.onUserSelect(s), y.onOpenChange(!1);
    }
    return Ye(R, "handleSelect"), /* @__PURE__ */ U.jsx(
      cR,
      {
        scope: c,
        value: s,
        disabled: d,
        textId: _,
        isSelected: b,
        onItemTextChange: f.useCallback((N) => {
          E((q) => q || (N?.textContent ?? "").trim());
        }, []),
        children: /* @__PURE__ */ U.jsx(
          mu.ItemSlot,
          {
            scope: c,
            value: s,
            disabled: d,
            textValue: h,
            children: /* @__PURE__ */ U.jsx(
              Je.div,
              {
                role: "option",
                "aria-labelledby": _,
                "data-highlighted": x ? "" : void 0,
                "aria-selected": b && x,
                "data-state": b ? "checked" : "unchecked",
                "aria-disabled": d || void 0,
                "data-disabled": d ? "" : void 0,
                tabIndex: d ? void 0 : -1,
                ...v,
                ref: C,
                onFocus: Pe(v.onFocus, () => T(!0)),
                onBlur: Pe(v.onBlur, () => T(!1)),
                onClick: Pe(v.onClick, (N) => {
                  d || A.current !== "mouse" && R(N);
                }),
                onPointerUp: Pe(v.onPointerUp, (N) => {
                  d || A.current === "mouse" && R(N);
                }),
                onPointerDown: Pe(v.onPointerDown, (N) => {
                  A.current = N.pointerType;
                }),
                onPointerMove: Pe(v.onPointerMove, (N) => {
                  A.current = N.pointerType, d ? g.onItemLeave?.() : A.current === "mouse" && N.currentTarget.focus({ preventScroll: !0 });
                }),
                onPointerLeave: Pe(v.onPointerLeave, (N) => {
                  N.currentTarget === document.activeElement && g.onItemLeave?.();
                }),
                onKeyDown: Pe(v.onKeyDown, (N) => {
                  d || N.target !== N.currentTarget || g.searchRef?.current !== "" && N.key === " " || (BO.includes(N.key) && R(N), N.key === " " && N.preventDefault());
                })
              }
            )
          }
        )
      }
    );
  }, "SelectItem")
), Pc = "SelectItemText", sR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, className: s, style: d, ...m } = o, v = ea(Pc, c), y = vu(Pc, c), g = lS(Pc, c), b = IO(Pc, c), [h, E] = f.useState(null), x = Hn(
      (R) => y.itemTextRefCallback?.(R, g.value, g.disabled)
    ), T = Ze(
      i,
      E,
      g.onItemTextChange,
      x
    ), w = h?.textContent, C = f.useMemo(
      () => /* @__PURE__ */ U.jsx("option", { value: g.value, disabled: g.disabled, children: w }, g.value),
      [g.disabled, g.value, w]
    ), { onNativeOptionAdd: _, onNativeOptionRemove: A } = b;
    return ct(() => (_(C), () => A(C)), [_, A, C]), /* @__PURE__ */ U.jsxs(U.Fragment, { children: [
      /* @__PURE__ */ U.jsx(Je.span, { id: g.textId, ...m, ref: T }),
      g.isSelected && v.valueNode && !v.valueNodeHasChildren && !Kr(v.value) ? Da.createPortal(m.children, v.valueNode) : null
    ] });
  }, "SelectItemText")
), fR = "SelectItemIndicator", dR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ Ye(function(o, i) {
    const { __scopeSelect: c, ...s } = o;
    return lS(fR, c).isSelected ? /* @__PURE__ */ U.jsx(Je.span, { "aria-hidden": !0, ...s, ref: i }) : null;
  }, "SelectItemIndicator")
), mR = "SelectBubbleInput", vR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ Ye(function({ __scopeSelect: o, ...i }, c) {
    const s = ea(mR, o), { value: d, onValueChange: m, required: v, disabled: y, name: g, autoComplete: b, form: h, userSelection: E } = s, { nativeOptions: x, nativeSelectKey: T } = s, w = f.useRef(null), C = Ze(c, w), _ = d ?? "", A = f.useRef(_), R = f.useRef(E), N = f.useRef(!1), q = Array.from(x).some(
      (P) => (P.props.value ?? "") === ""
    );
    return f.useEffect(() => {
      const P = w.current;
      if (!P) return;
      const B = window.HTMLSelectElement.prototype, Z = Object.getOwnPropertyDescriptor(
        B,
        "value"
      ).set, le = E !== null && E !== R.current;
      R.current = E;
      const J = A.current !== _;
      A.current = _;
      const W = le && J;
      if (le && !J && E.value !== _ && !E.hasConsumerStoppedPropagation && Z) {
        N.current = !0;
        try {
          Z.call(P, E.value), P.dispatchEvent(new Event("change", { bubbles: !0 }));
        } finally {
          N.current = !1, Z.call(P, _);
        }
        return;
      }
      const oe = W && !E.hasConsumerStoppedPropagation;
      if (J && Z) {
        const re = new Event("change", { bubbles: oe });
        Z.call(P, _), P.dispatchEvent(re);
      }
    }, [_, E]), /* @__PURE__ */ U.jsxs(
      Je.select,
      {
        "aria-hidden": !0,
        required: v,
        tabIndex: -1,
        name: g,
        autoComplete: b,
        disabled: y,
        form: h,
        onChange: (P) => {
          N.current || m(P.target.value);
        },
        ...i,
        style: { ...X0, ...i.style },
        ref: C,
        defaultValue: _,
        children: [
          Kr(d) && !q ? /* @__PURE__ */ U.jsx("option", { value: "" }) : null,
          Array.from(x)
        ]
      },
      T
    );
  }, "SelectBubbleInput")
);
function aS(a) {
  return typeof a == "function";
}
Ye(aS, "isFunction");
function Kr(a) {
  return a === "" || a === void 0;
}
Ye(Kr, "shouldShowPlaceholder");
function pm(a) {
  const o = Hn(a), i = f.useRef(""), c = f.useRef(0), s = f.useCallback(
    (m) => {
      const v = i.current + m;
      o(v);
      function y(g) {
        i.current = g, window.clearTimeout(c.current), g !== "" && (c.current = window.setTimeout(() => y(""), 1e3));
      }
      Ye(y, "updateSearch"), y(v);
    },
    [o]
  ), d = f.useCallback(() => {
    i.current = "", window.clearTimeout(c.current);
  }, []);
  return f.useEffect(() => () => window.clearTimeout(c.current), []), [i, s, d];
}
Ye(pm, "useTypeaheadSearch");
function hm(a, o, i) {
  const s = o.length > 1 && Array.from(o).every((g) => g === o[0]) ? o[0] : o, d = i ? a.indexOf(i) : -1;
  let m = oS(a, Math.max(d, 0));
  s.length === 1 && (m = m.filter((g) => g !== i));
  const y = m.find(
    (g) => g.textValue.toLowerCase().startsWith(s.toLowerCase())
  );
  return y !== i ? y : void 0;
}
Ye(hm, "findNextItem");
function oS(a, o) {
  return a.map((i, c) => a[(o + c) % a.length]);
}
Ye(oS, "wrapArray");
var pR = Object.defineProperty, en = (a, o) => pR(a, "name", { value: o, configurable: !0 }), gm = "Dialog", [rS, tD] = /* @__PURE__ */ Jl(gm), [hR, Pn] = rS(gm), gR = /* @__PURE__ */ en((a) => {
  const {
    __scopeDialog: o,
    children: i,
    open: c,
    defaultOpen: s,
    onOpenChange: d,
    modal: m = !0
  } = a, v = f.useRef(null), y = f.useRef(null), { nodes: g, registry: b } = r0(), [h, E] = Uo({
    prop: c,
    defaultProp: s ?? !1,
    onChange: d,
    caller: gm
  }), [x, T] = f.useState(0), [w, C] = f.useState(0);
  return /* @__PURE__ */ U.jsx(
    hR,
    {
      scope: o,
      triggerRef: v,
      contentRef: y,
      contentId: Oa(),
      titleId: Oa(),
      descriptionId: Oa(),
      titlePresent: x > 0,
      descriptionPresent: w > 0,
      setTitleCount: T,
      setDescriptionCount: C,
      open: h,
      onOpenChange: E,
      onOpenToggle: f.useCallback(() => E((_) => !_), [E]),
      modal: m,
      branchNodes: g,
      branchRegistry: b,
      children: i
    }
  );
}, "Dialog"), iS = "DialogPortal", [yR, cS] = rS(iS, {
  forceMount: void 0
}), bR = /* @__PURE__ */ en((a) => {
  const { __scopeDialog: o, forceMount: i, children: c, container: s } = a, d = Pn(iS, o);
  return /* @__PURE__ */ U.jsx(yR, { scope: o, forceMount: i, children: f.Children.map(c, (m) => /* @__PURE__ */ U.jsx(ko, { present: i || d.open, children: /* @__PURE__ */ U.jsx(fm, { asChild: !0, container: s, children: m }) })) });
}, "DialogPortal"), Ld = "DialogOverlay", SR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ en(function(o, i) {
    const c = cS(Ld, o.__scopeDialog), { forceMount: s = c.forceMount, ...d } = o, m = Pn(Ld, o.__scopeDialog);
    return m.modal ? /* @__PURE__ */ U.jsx(ko, { present: s || m.open, children: /* @__PURE__ */ U.jsx(CR, { ...d, ref: i }) }) : null;
  }, "DialogOverlay")
), ER = /* @__PURE__ */ Yl("DialogOverlay.RemoveScroll"), CR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ en(function(o, i) {
    const { __scopeDialog: c, ...s } = o, d = Pn(Ld, c), m = e0(), v = Ze(i, m);
    return (
      // Make sure `Content` is scrollable even when it doesn't live inside
      // `RemoveScroll` (eg. when `Overlay` and `Content` are siblings). Nested
      // layers are registered as branches and added as shards so they remain
      // scrollable too. See https://github.com/radix-ui/primitives/issues/3423
      /* @__PURE__ */ U.jsx(
        du,
        {
          as: ER,
          allowPinchZoom: !0,
          shards: f.useMemo(
            () => [d.contentRef, ...d.branchNodes.map((y) => ({ current: y }))],
            [d.contentRef, d.branchNodes]
          ),
          children: /* @__PURE__ */ U.jsx(
            Je.div,
            {
              "data-state": ym(d.open),
              ...s,
              ref: v,
              style: { pointerEvents: "auto", ...s.style }
            }
          )
        }
      )
    );
  }, "DialogOverlayImpl")
), Ir = "DialogContent", xR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ en(function(o, i) {
    const c = cS(Ir, o.__scopeDialog), { forceMount: s = c.forceMount, ...d } = o, m = Pn(Ir, o.__scopeDialog);
    return /* @__PURE__ */ U.jsx(ko, { present: s || m.open, children: m.modal ? /* @__PURE__ */ U.jsx(wR, { ...d, ref: i }) : /* @__PURE__ */ U.jsx(TR, { ...d, ref: i }) });
  }, "DialogContent")
), wR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ en(function(o, i) {
    const c = Pn(Ir, o.__scopeDialog), s = f.useRef(null), d = Ze(i, c.contentRef, s);
    return f.useEffect(() => {
      const m = s.current;
      if (m) return dm(m);
    }, []), /* @__PURE__ */ U.jsx(
      uS,
      {
        ...o,
        ref: d,
        trapFocus: c.open,
        disableOutsidePointerEvents: c.open,
        onCloseAutoFocus: Pe(o.onCloseAutoFocus, (m) => {
          m.preventDefault(), c.triggerRef.current?.focus();
        }),
        onPointerDownOutside: Pe(o.onPointerDownOutside, (m) => {
          const v = m.detail.originalEvent, y = v.button === 0 && v.ctrlKey === !0;
          (v.button === 2 || y) && m.preventDefault();
        }),
        onFocusOutside: Pe(
          o.onFocusOutside,
          (m) => m.preventDefault()
        )
      }
    );
  }, "DialogContentModal")
), TR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ en(function(o, i) {
    const c = Pn(Ir, o.__scopeDialog), s = f.useRef(!1), d = f.useRef(!1);
    return /* @__PURE__ */ U.jsx(
      uS,
      {
        ...o,
        ref: i,
        trapFocus: !1,
        disableOutsidePointerEvents: !1,
        onCloseAutoFocus: (m) => {
          o.onCloseAutoFocus?.(m), m.defaultPrevented || (s.current || c.triggerRef.current?.focus(), m.preventDefault()), s.current = !1, d.current = !1;
        },
        onInteractOutside: (m) => {
          o.onInteractOutside?.(m), m.defaultPrevented || (s.current = !0, m.detail.originalEvent.type === "pointerdown" && (d.current = !0));
          const v = m.target;
          c.triggerRef.current?.contains(v) && m.preventDefault(), m.detail.originalEvent.type === "focusin" && d.current && m.preventDefault();
        }
      }
    );
  }, "DialogContentNonModal")
), uS = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ en(function(o, i) {
    const {
      __scopeDialog: c,
      trapFocus: s,
      onOpenAutoFocus: d,
      onCloseAutoFocus: m,
      "aria-describedby": v,
      children: y,
      ...g
    } = o, b = Pn(Ir, c);
    return lu(), /* @__PURE__ */ U.jsx(o0, { registry: b.branchRegistry, children: /* @__PURE__ */ U.jsx(
      l0,
      {
        asChild: !0,
        loop: !0,
        trapped: s,
        branches: b.branchNodes,
        onMountAutoFocus: d,
        onUnmountAutoFocus: m,
        children: /* @__PURE__ */ U.jsx(
          tm,
          {
            role: "dialog",
            id: b.contentId,
            "aria-labelledby": b.titlePresent ? b.titleId : void 0,
            "aria-describedby": b.descriptionPresent ? sS(v, b.descriptionId) : v,
            "data-state": ym(b.open),
            ...g,
            ref: i,
            deferPointerDownOutside: !0,
            onDismiss: () => b.onOpenChange(!1),
            children: y
          }
        )
      }
    ) });
  }, "DialogContentImpl")
), _R = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ en(function(o, i) {
    const { __scopeDialog: c, ...s } = o, d = Pn("DialogTitle", c), { setTitleCount: m } = d;
    return ct(() => (m((v) => v + 1), () => m((v) => v - 1)), [m]), /* @__PURE__ */ U.jsx(Je.h2, { id: d.titleId, ...s, ref: i });
  }, "DialogTitle")
), OR = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ en(function(o, i) {
    const { __scopeDialog: c, ...s } = o, d = Pn("DialogDescription", c), { setDescriptionCount: m } = d;
    return ct(() => (m((v) => v + 1), () => m((v) => v - 1)), [m]), /* @__PURE__ */ U.jsx(Je.p, { id: d.descriptionId, ...s, ref: i });
  }, "DialogDescription")
), RR = "DialogClose", AR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ en(function(o, i) {
    const { __scopeDialog: c, ...s } = o, d = Pn(RR, c);
    return /* @__PURE__ */ U.jsx(
      Je.button,
      {
        type: "button",
        ...s,
        ref: i,
        onClick: Pe(o.onClick, () => d.onOpenChange(!1))
      }
    );
  }, "DialogClose")
);
function sS(...a) {
  const o = /* @__PURE__ */ new Set();
  for (const i of a)
    if (typeof i == "string")
      for (const c of String(i).trim().split(/\s+/))
        c && o.add(c);
  return o.size > 0 ? Array.from(o).join(" ") : void 0;
}
en(sS, "concatAriaDescribedby");
function ym(a) {
  return a ? "open" : "closed";
}
en(ym, "getState");
var NR = Object.defineProperty, dt = (a, o) => NR(a, "name", { value: o, configurable: !0 }), [bm, nD] = /* @__PURE__ */ Jl("Tooltip", [
  uu
]), Sm = uu(), MR = "TooltipProvider", DR = 700, Hd = "tooltip.open", [zR, Em] = bm(MR), UR = /* @__PURE__ */ dt((a) => {
  const {
    __scopeTooltip: o,
    delayDuration: i = DR,
    skipDelayDuration: c = 300,
    disableHoverableContent: s = !1,
    children: d
  } = a, m = f.useRef(!0), v = f.useRef(!1), y = f.useRef(0);
  return f.useEffect(() => {
    const g = y.current;
    return () => window.clearTimeout(g);
  }, []), /* @__PURE__ */ U.jsx(
    zR,
    {
      scope: o,
      isOpenDelayedRef: m,
      delayDuration: i,
      onOpen: f.useCallback(() => {
        c <= 0 || (window.clearTimeout(y.current), m.current = !1);
      }, [c]),
      onClose: f.useCallback(() => {
        c <= 0 || (window.clearTimeout(y.current), y.current = window.setTimeout(
          () => m.current = !0,
          c
        ));
      }, [c]),
      isPointerInTransitRef: v,
      onPointerInTransitChange: f.useCallback((g) => {
        v.current = g;
      }, []),
      disableHoverableContent: s,
      children: d
    }
  );
}, "TooltipProvider"), Bd = "Tooltip", [jR, Qr] = bm(Bd), LR = /* @__PURE__ */ dt((a) => {
  const {
    __scopeTooltip: o,
    children: i,
    open: c,
    defaultOpen: s,
    onOpenChange: d,
    disableHoverableContent: m,
    delayDuration: v
  } = a, y = Em(Bd, a.__scopeTooltip), g = Sm(o), [b, h] = f.useState(null), [E, x] = f.useState(void 0), T = Oa(), w = f.useRef(0), C = m ?? y.disableHoverableContent, _ = v ?? y.delayDuration, A = f.useRef(!1), [R, N] = Uo({
    prop: c,
    defaultProp: s ?? !1,
    onChange: /* @__PURE__ */ dt((le) => {
      le ? (y.onOpen(), document.dispatchEvent(new CustomEvent(Hd))) : y.onClose(), d?.(le);
    }, "onChange"),
    caller: Bd
  }), q = f.useMemo(() => R ? A.current ? "delayed-open" : "instant-open" : "closed", [R]), P = f.useCallback(() => {
    window.clearTimeout(w.current), w.current = 0, A.current = !1, N(!0);
  }, [N]), B = f.useCallback(() => {
    window.clearTimeout(w.current), w.current = 0, N(!1);
  }, [N]), z = f.useCallback(() => {
    window.clearTimeout(w.current), w.current = window.setTimeout(() => {
      A.current = !0, N(!0), w.current = 0;
    }, _);
  }, [_, N]);
  f.useEffect(() => () => {
    w.current && (window.clearTimeout(w.current), w.current = 0);
  }, []);
  const Z = E ?? T;
  return /* @__PURE__ */ U.jsx(H0, { ...g, children: /* @__PURE__ */ U.jsx(
    jR,
    {
      scope: o,
      contentId: Z,
      setContentId: x,
      open: R,
      stateAttribute: q,
      trigger: b,
      onTriggerChange: h,
      onTriggerEnter: f.useCallback(() => {
        y.isOpenDelayedRef.current ? z() : P();
      }, [y.isOpenDelayedRef, z, P]),
      onTriggerLeave: f.useCallback(() => {
        C ? B() : (window.clearTimeout(w.current), w.current = 0);
      }, [B, C]),
      onOpen: P,
      onClose: B,
      disableHoverableContent: C,
      children: i
    }
  ) });
}, "Tooltip"), Fy = "TooltipTrigger", HR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ dt(function(o, i) {
    const { __scopeTooltip: c, "aria-describedby": s, ...d } = o, m = Qr(Fy, c), v = Em(Fy, c), y = Sm(c), g = f.useRef(null), b = Ze(i, g, m.onTriggerChange), h = f.useRef(!1), E = f.useRef(!1), x = f.useCallback(() => h.current = !1, []);
    return f.useEffect(() => () => document.removeEventListener("pointerup", x), [x]), /* @__PURE__ */ U.jsx(B0, { asChild: !0, ...y, children: /* @__PURE__ */ U.jsx(
      Je.button,
      {
        "aria-describedby": m.open ? bS(s, m.contentId) : s,
        "data-state": m.stateAttribute,
        ...d,
        ref: b,
        onPointerMove: Pe(o.onPointerMove, (T) => {
          T.pointerType !== "touch" && !E.current && !v.isPointerInTransitRef.current && (m.onTriggerEnter(), E.current = !0);
        }),
        onPointerLeave: Pe(o.onPointerLeave, () => {
          m.onTriggerLeave(), E.current = !1;
        }),
        onPointerDown: Pe(o.onPointerDown, () => {
          m.open && m.onClose(), h.current = !0, document.addEventListener("pointerup", x, { once: !0 });
        }),
        onFocus: Pe(o.onFocus, () => {
          h.current || m.onOpen();
        }),
        onBlur: Pe(o.onBlur, m.onClose),
        onClick: Pe(o.onClick, m.onClose)
      }
    ) });
  }, "TooltipTrigger")
), fS = "TooltipPortal", [BR, kR] = bm(fS, {
  forceMount: void 0
}), PR = /* @__PURE__ */ dt((a) => {
  const { __scopeTooltip: o, forceMount: i, children: c, container: s } = a, d = Qr(fS, o);
  return /* @__PURE__ */ U.jsx(BR, { scope: o, forceMount: i, children: /* @__PURE__ */ U.jsx(ko, { present: i || d.open, children: /* @__PURE__ */ U.jsx(fm, { asChild: !0, container: s, children: c }) }) });
}, "TooltipPortal"), Vr = "TooltipContent", GR = /* @__PURE__ */ f.forwardRef(
  /* @__PURE__ */ dt(function(o, i) {
    const c = kR(Vr, o.__scopeTooltip), { forceMount: s = c.forceMount, side: d = "top", ...m } = o, v = Qr(Vr, o.__scopeTooltip);
    return /* @__PURE__ */ U.jsx(ko, { present: s || v.open, children: v.disableHoverableContent ? /* @__PURE__ */ U.jsx(dS, { side: d, ...m, ref: i }) : /* @__PURE__ */ U.jsx(IR, { side: d, ...m, ref: i }) });
  }, "TooltipContent")
), IR = /* @__PURE__ */ f.forwardRef(/* @__PURE__ */ dt(function(o, i) {
  const c = Qr(Vr, o.__scopeTooltip), s = Em(Vr, o.__scopeTooltip), d = f.useRef(null), m = Ze(i, d), [v, y] = f.useState(null), { trigger: g, onClose: b } = c, h = d.current, { onPointerInTransitChange: E } = s, x = f.useCallback(() => {
    y(null), E(!1);
  }, [E]), T = f.useCallback(
    (w, C) => {
      const _ = w.currentTarget, A = { x: w.clientX, y: w.clientY }, R = mS(A, _.getBoundingClientRect()), N = vS(A, R), q = pS(C.getBoundingClientRect()), P = gS([...N, ...q]);
      y(P), E(!0);
    },
    [E]
  );
  return f.useEffect(() => () => x(), [x]), f.useEffect(() => {
    if (g && h) {
      const w = /* @__PURE__ */ dt((_) => T(_, h), "handleTriggerLeave"), C = /* @__PURE__ */ dt((_) => T(_, g), "handleContentLeave");
      return g.addEventListener("pointerleave", w), h.addEventListener("pointerleave", C), () => {
        g.removeEventListener("pointerleave", w), h.removeEventListener("pointerleave", C);
      };
    }
  }, [g, h, T, x]), f.useEffect(() => {
    if (v) {
      const w = /* @__PURE__ */ dt((C) => {
        const _ = C.target, A = { x: C.clientX, y: C.clientY }, R = g?.contains(_) || h?.contains(_), N = !hS(A, v);
        R ? x() : N && (x(), b());
      }, "handleTrackPointerGrace");
      return document.addEventListener("pointermove", w), () => document.removeEventListener("pointermove", w);
    }
  }, [g, h, v, b, x]), /* @__PURE__ */ U.jsx(dS, { ...o, ref: m });
}, "TooltipContentHoverable")), VR = /* @__PURE__ */ Lb("TooltipContent"), dS = /* @__PURE__ */ f.forwardRef(
  // blank line to reduce diff noise
  /* @__PURE__ */ dt(function(o, i) {
    const {
      __scopeTooltip: c,
      children: s,
      "aria-label": d,
      id: m,
      onEscapeKeyDown: v,
      onPointerDownOutside: y,
      ...g
    } = o, b = Qr(Vr, c), h = Sm(c), { onClose: E } = b, [x, T] = f.useState(null), w = Ze(i, T);
    i0(x), f.useEffect(() => (document.addEventListener(Hd, E), () => document.removeEventListener(Hd, E)), [E]), f.useEffect(() => {
      if (b.trigger) {
        const _ = /* @__PURE__ */ dt((A) => {
          A.target instanceof Node && A.target.contains(b.trigger) && E();
        }, "handleScroll");
        return window.addEventListener("scroll", _, { capture: !0 }), () => window.removeEventListener("scroll", _, { capture: !0 });
      }
    }, [b.trigger, E]);
    const { setContentId: C } = b;
    return ct(() => (C(m), () => {
      C(void 0);
    }), [m, C]), /* @__PURE__ */ U.jsx(
      tm,
      {
        asChild: !0,
        disableOutsidePointerEvents: !1,
        onEscapeKeyDown: v,
        onPointerDownOutside: y,
        onFocusOutside: (_) => _.preventDefault(),
        onDismiss: E,
        children: /* @__PURE__ */ U.jsxs(
          P0,
          {
            "data-state": b.stateAttribute,
            role: d ? void 0 : "tooltip",
            id: d ? void 0 : b.contentId,
            ...h,
            ...g,
            ref: w,
            style: {
              ...g.style,
              "--radix-tooltip-content-transform-origin": "var(--radix-popper-transform-origin)",
              "--radix-tooltip-content-available-width": "var(--radix-popper-available-width)",
              "--radix-tooltip-content-available-height": "var(--radix-popper-available-height)",
              "--radix-tooltip-trigger-width": "var(--radix-popper-anchor-width)",
              "--radix-tooltip-trigger-height": "var(--radix-popper-anchor-height)"
            },
            children: [
              /* @__PURE__ */ U.jsx(VR, { children: s }),
              d ? /* @__PURE__ */ U.jsx(Z_, { id: b.contentId, role: "tooltip", children: d }) : null
            ]
          }
        )
      }
    );
  }, "TooltipContentImpl")
);
function mS(a, o) {
  const i = Math.abs(o.top - a.y), c = Math.abs(o.bottom - a.y), s = Math.abs(o.right - a.x), d = Math.abs(o.left - a.x);
  switch (Math.min(i, c, s, d)) {
    case d:
      return "left";
    case s:
      return "right";
    case i:
      return "top";
    case c:
      return "bottom";
    default:
      throw new Error("unreachable");
  }
}
dt(mS, "getExitSideFromRect");
function vS(a, o, i = 5) {
  const c = [];
  switch (o) {
    case "top":
      c.push(
        { x: a.x - i, y: a.y + i },
        { x: a.x + i, y: a.y + i }
      );
      break;
    case "bottom":
      c.push(
        { x: a.x - i, y: a.y - i },
        { x: a.x + i, y: a.y - i }
      );
      break;
    case "left":
      c.push(
        { x: a.x + i, y: a.y - i },
        { x: a.x + i, y: a.y + i }
      );
      break;
    case "right":
      c.push(
        { x: a.x - i, y: a.y - i },
        { x: a.x - i, y: a.y + i }
      );
      break;
  }
  return c;
}
dt(vS, "getPaddedExitPoints");
function pS(a) {
  const { top: o, right: i, bottom: c, left: s } = a;
  return [
    { x: s, y: o },
    { x: i, y: o },
    { x: i, y: c },
    { x: s, y: c }
  ];
}
dt(pS, "getPointsFromRect");
function hS(a, o) {
  const { x: i, y: c } = a;
  let s = !1;
  for (let d = 0, m = o.length - 1; d < o.length; m = d++) {
    const v = o[d], y = o[m], g = v.x, b = v.y, h = y.x, E = y.y;
    b > c != E > c && i < (h - g) * (c - b) / (E - b) + g && (s = !s);
  }
  return s;
}
dt(hS, "isPointInPolygon");
function gS(a) {
  const o = a.slice();
  return o.sort((i, c) => i.x < c.x ? -1 : i.x > c.x ? 1 : i.y < c.y ? -1 : i.y > c.y ? 1 : 0), yS(o);
}
dt(gS, "getHull");
function yS(a) {
  if (a.length <= 1) return a.slice();
  const o = [];
  for (let c = 0; c < a.length; c++) {
    const s = a[c];
    for (; o.length >= 2; ) {
      const d = o[o.length - 1], m = o[o.length - 2];
      if ((d.x - m.x) * (s.y - m.y) >= (d.y - m.y) * (s.x - m.x)) o.pop();
      else break;
    }
    o.push(s);
  }
  o.pop();
  const i = [];
  for (let c = a.length - 1; c >= 0; c--) {
    const s = a[c];
    for (; i.length >= 2; ) {
      const d = i[i.length - 1], m = i[i.length - 2];
      if ((d.x - m.x) * (s.y - m.y) >= (d.y - m.y) * (s.x - m.x)) i.pop();
      else break;
    }
    i.push(s);
  }
  return i.pop(), o.length === 1 && i.length === 1 && o[0].x === i[0].x && o[0].y === i[0].y ? o : o.concat(i);
}
dt(yS, "getHullPresorted");
function bS(...a) {
  const o = /* @__PURE__ */ new Set();
  for (const i of a)
    if (typeof i == "string")
      for (const c of String(i).trim().split(/\s+/))
        c && o.add(c);
  return o.size > 0 ? Array.from(o).join(" ") : void 0;
}
dt(bS, "concatAriaDescribedby");
function ze(a, o, { checkForDefaultPrevented: i = !0 } = {}) {
  return function(s) {
    if (a?.(s), i === !1 || !s.defaultPrevented)
      return o?.(s);
  };
}
function $y(a, o) {
  if (typeof a == "function")
    return a(o);
  a != null && (a.current = o);
}
function pu(...a) {
  return (o) => {
    let i = !1;
    const c = a.map((s) => {
      const d = $y(s, o);
      return !i && typeof d == "function" && (i = !0), d;
    });
    if (i)
      return () => {
        for (let s = 0; s < c.length; s++) {
          const d = c[s];
          typeof d == "function" ? d() : $y(a[s], null);
        }
      };
  };
}
function Gt(...a) {
  return f.useCallback(pu(...a), a);
}
function Zr(a, o = []) {
  let i = [];
  function c(d, m) {
    const v = f.createContext(m), y = i.length;
    i = [...i, m];
    const g = (h) => {
      const { scope: E, children: x, ...T } = h, w = E?.[a]?.[y] || v, C = f.useMemo(() => T, Object.values(T));
      return /* @__PURE__ */ U.jsx(w.Provider, { value: C, children: x });
    };
    g.displayName = d + "Provider";
    function b(h, E) {
      const x = E?.[a]?.[y] || v, T = f.useContext(x);
      if (T) return T;
      if (m !== void 0) return m;
      throw new Error(`\`${h}\` must be used within \`${d}\``);
    }
    return [g, b];
  }
  const s = () => {
    const d = i.map((m) => f.createContext(m));
    return function(v) {
      const y = v?.[a] || d;
      return f.useMemo(
        () => ({ [`__scope${a}`]: { ...v, [a]: y } }),
        [v, y]
      );
    };
  };
  return s.scopeName = a, [c, YR(s, ...o)];
}
function YR(...a) {
  const o = a[0];
  if (a.length === 1) return o;
  const i = () => {
    const c = a.map((s) => ({
      useScope: s(),
      scopeName: s.scopeName
    }));
    return function(d) {
      const m = c.reduce((v, { useScope: y, scopeName: g }) => {
        const h = y(d)[`__scope${g}`];
        return { ...v, ...h };
      }, {});
      return f.useMemo(() => ({ [`__scope${o.scopeName}`]: m }), [m]);
    };
  };
  return i.scopeName = o.scopeName, i;
}
var Ql = globalThis?.document ? f.useLayoutEffect : () => {
}, qR = Fl[" useInsertionEffect ".trim().toString()] || Ql;
function SS({
  prop: a,
  defaultProp: o,
  onChange: i = () => {
  },
  caller: c
}) {
  const [s, d, m] = XR({
    defaultProp: o,
    onChange: i
  }), v = a !== void 0, y = v ? a : s;
  {
    const b = f.useRef(a !== void 0);
    f.useEffect(() => {
      const h = b.current;
      h !== v && console.warn(
        `${c} is changing from ${h ? "controlled" : "uncontrolled"} to ${v ? "controlled" : "uncontrolled"}. Components should not switch from controlled to uncontrolled (or vice versa). Decide between using a controlled or uncontrolled value for the lifetime of the component.`
      ), b.current = v;
    }, [v, c]);
  }
  const g = f.useCallback(
    (b) => {
      if (v) {
        const h = KR(b) ? b(a) : b;
        h !== a && m.current?.(h);
      } else
        d(b);
    },
    [v, a, d, m]
  );
  return [y, g];
}
function XR({
  defaultProp: a,
  onChange: o
}) {
  const [i, c] = f.useState(a), s = f.useRef(i), d = f.useRef(o);
  return qR(() => {
    d.current = o;
  }, [o]), f.useEffect(() => {
    s.current !== i && (d.current?.(i), s.current = i);
  }, [i, s]), [i, c, d];
}
function KR(a) {
  return typeof a == "function";
}
// @__NO_SIDE_EFFECTS__
function eu(a) {
  const o = /* @__PURE__ */ QR(a), i = f.forwardRef((c, s) => {
    const { children: d, ...m } = c, v = f.Children.toArray(d), y = v.find(FR);
    if (y) {
      const g = y.props.children, b = v.map((h) => h === y ? f.Children.count(g) > 1 ? f.Children.only(null) : f.isValidElement(g) ? g.props.children : null : h);
      return /* @__PURE__ */ U.jsx(o, { ...m, ref: s, children: f.isValidElement(g) ? f.cloneElement(g, void 0, b) : null });
    }
    return /* @__PURE__ */ U.jsx(o, { ...m, ref: s, children: d });
  });
  return i.displayName = `${a}.Slot`, i;
}
// @__NO_SIDE_EFFECTS__
function QR(a) {
  const o = f.forwardRef((i, c) => {
    const { children: s, ...d } = i;
    if (f.isValidElement(s)) {
      const m = JR(s), v = $R(d, s.props);
      return s.type !== f.Fragment && (v.ref = c ? pu(c, m) : m), f.cloneElement(s, v);
    }
    return f.Children.count(s) > 1 ? f.Children.only(null) : null;
  });
  return o.displayName = `${a}.SlotClone`, o;
}
var ZR = /* @__PURE__ */ Symbol("radix.slottable");
function FR(a) {
  return f.isValidElement(a) && typeof a.type == "function" && "__radixId" in a.type && a.type.__radixId === ZR;
}
function $R(a, o) {
  const i = { ...o };
  for (const c in o) {
    const s = a[c], d = o[c];
    /^on[A-Z]/.test(c) ? s && d ? i[c] = (...v) => {
      const y = d(...v);
      return s(...v), y;
    } : s && (i[c] = s) : c === "style" ? i[c] = { ...s, ...d } : c === "className" && (i[c] = [s, d].filter(Boolean).join(" "));
  }
  return { ...a, ...i };
}
function JR(a) {
  let o = Object.getOwnPropertyDescriptor(a.props, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning;
  return i ? a.ref : (o = Object.getOwnPropertyDescriptor(a, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning, i ? a.props.ref : a.props.ref || a.ref);
}
var WR = [
  "a",
  "button",
  "div",
  "form",
  "h2",
  "h3",
  "img",
  "input",
  "label",
  "li",
  "nav",
  "ol",
  "p",
  "select",
  "span",
  "svg",
  "ul"
], Mt = WR.reduce((a, o) => {
  const i = /* @__PURE__ */ eu(`Primitive.${o}`), c = f.forwardRef((s, d) => {
    const { asChild: m, ...v } = s, y = m ? i : o;
    return typeof window < "u" && (window[/* @__PURE__ */ Symbol.for("radix-ui")] = !0), /* @__PURE__ */ U.jsx(y, { ...v, ref: d });
  });
  return c.displayName = `Primitive.${o}`, { ...a, [o]: c };
}, {});
function ES(a, o) {
  a && Da.flushSync(() => a.dispatchEvent(o));
}
function CS(a) {
  const o = a + "CollectionProvider", [i, c] = Zr(o), [s, d] = i(
    o,
    { collectionRef: { current: null }, itemMap: /* @__PURE__ */ new Map() }
  ), m = (w) => {
    const { scope: C, children: _ } = w, A = Un.useRef(null), R = Un.useRef(/* @__PURE__ */ new Map()).current;
    return /* @__PURE__ */ U.jsx(s, { scope: C, itemMap: R, collectionRef: A, children: _ });
  };
  m.displayName = o;
  const v = a + "CollectionSlot", y = /* @__PURE__ */ eu(v), g = Un.forwardRef(
    (w, C) => {
      const { scope: _, children: A } = w, R = d(v, _), N = Gt(C, R.collectionRef);
      return /* @__PURE__ */ U.jsx(y, { ref: N, children: A });
    }
  );
  g.displayName = v;
  const b = a + "CollectionItemSlot", h = "data-radix-collection-item", E = /* @__PURE__ */ eu(b), x = Un.forwardRef(
    (w, C) => {
      const { scope: _, children: A, ...R } = w, N = Un.useRef(null), q = Gt(C, N), P = d(b, _);
      return Un.useEffect(() => (P.itemMap.set(N, { ref: N, ...R }), () => {
        P.itemMap.delete(N);
      })), /* @__PURE__ */ U.jsx(E, { [h]: "", ref: q, children: A });
    }
  );
  x.displayName = b;
  function T(w) {
    const C = d(a + "CollectionConsumer", w);
    return Un.useCallback(() => {
      const A = C.collectionRef.current;
      if (!A) return [];
      const R = Array.from(A.querySelectorAll(`[${h}]`));
      return Array.from(C.itemMap.values()).sort(
        (P, B) => R.indexOf(P.ref.current) - R.indexOf(B.ref.current)
      );
    }, [C.collectionRef, C.itemMap]);
  }
  return [
    { Provider: m, Slot: g, ItemSlot: x },
    T,
    c
  ];
}
var eA = f.createContext(void 0);
function xS(a) {
  const o = f.useContext(eA);
  return a || o || "ltr";
}
function cl(a) {
  const o = f.useRef(a);
  return f.useEffect(() => {
    o.current = a;
  }), f.useMemo(() => (...i) => o.current?.(...i), []);
}
function tA(a, o = globalThis?.document) {
  const i = cl(a);
  f.useEffect(() => {
    const c = (s) => {
      s.key === "Escape" && i(s);
    };
    return o.addEventListener("keydown", c, { capture: !0 }), () => o.removeEventListener("keydown", c, { capture: !0 });
  }, [i, o]);
}
var nA = "DismissableLayer", kd = "dismissableLayer.update", lA = "dismissableLayer.pointerDownOutside", aA = "dismissableLayer.focusOutside", Jy, wS = f.createContext({
  layers: /* @__PURE__ */ new Set(),
  layersWithOutsidePointerEventsDisabled: /* @__PURE__ */ new Set(),
  branches: /* @__PURE__ */ new Set()
}), TS = f.forwardRef(
  (a, o) => {
    const {
      disableOutsidePointerEvents: i = !1,
      onEscapeKeyDown: c,
      onPointerDownOutside: s,
      onFocusOutside: d,
      onInteractOutside: m,
      onDismiss: v,
      ...y
    } = a, g = f.useContext(wS), [b, h] = f.useState(null), E = b?.ownerDocument ?? globalThis?.document, [, x] = f.useState({}), T = Gt(o, (B) => h(B)), w = Array.from(g.layers), [C] = [...g.layersWithOutsidePointerEventsDisabled].slice(-1), _ = w.indexOf(C), A = b ? w.indexOf(b) : -1, R = g.layersWithOutsidePointerEventsDisabled.size > 0, N = A >= _, q = iA((B) => {
      const z = B.target, Z = [...g.branches].some((le) => le.contains(z));
      !N || Z || (s?.(B), m?.(B), B.defaultPrevented || v?.());
    }, E), P = cA((B) => {
      const z = B.target;
      [...g.branches].some((le) => le.contains(z)) || (d?.(B), m?.(B), B.defaultPrevented || v?.());
    }, E);
    return tA((B) => {
      A === g.layers.size - 1 && (c?.(B), !B.defaultPrevented && v && (B.preventDefault(), v()));
    }, E), f.useEffect(() => {
      if (b)
        return i && (g.layersWithOutsidePointerEventsDisabled.size === 0 && (Jy = E.body.style.pointerEvents, E.body.style.pointerEvents = "none"), g.layersWithOutsidePointerEventsDisabled.add(b)), g.layers.add(b), Wy(), () => {
          i && g.layersWithOutsidePointerEventsDisabled.size === 1 && (E.body.style.pointerEvents = Jy);
        };
    }, [b, E, i, g]), f.useEffect(() => () => {
      b && (g.layers.delete(b), g.layersWithOutsidePointerEventsDisabled.delete(b), Wy());
    }, [b, g]), f.useEffect(() => {
      const B = () => x({});
      return document.addEventListener(kd, B), () => document.removeEventListener(kd, B);
    }, []), /* @__PURE__ */ U.jsx(
      Mt.div,
      {
        ...y,
        ref: T,
        style: {
          pointerEvents: R ? N ? "auto" : "none" : void 0,
          ...a.style
        },
        onFocusCapture: ze(a.onFocusCapture, P.onFocusCapture),
        onBlurCapture: ze(a.onBlurCapture, P.onBlurCapture),
        onPointerDownCapture: ze(
          a.onPointerDownCapture,
          q.onPointerDownCapture
        )
      }
    );
  }
);
TS.displayName = nA;
var oA = "DismissableLayerBranch", rA = f.forwardRef((a, o) => {
  const i = f.useContext(wS), c = f.useRef(null), s = Gt(o, c);
  return f.useEffect(() => {
    const d = c.current;
    if (d)
      return i.branches.add(d), () => {
        i.branches.delete(d);
      };
  }, [i.branches]), /* @__PURE__ */ U.jsx(Mt.div, { ...a, ref: s });
});
rA.displayName = oA;
function iA(a, o = globalThis?.document) {
  const i = cl(a), c = f.useRef(!1), s = f.useRef(() => {
  });
  return f.useEffect(() => {
    const d = (v) => {
      if (v.target && !c.current) {
        let y = function() {
          _S(
            lA,
            i,
            g,
            { discrete: !0 }
          );
        };
        const g = { originalEvent: v };
        v.pointerType === "touch" ? (o.removeEventListener("click", s.current), s.current = y, o.addEventListener("click", s.current, { once: !0 })) : y();
      } else
        o.removeEventListener("click", s.current);
      c.current = !1;
    }, m = window.setTimeout(() => {
      o.addEventListener("pointerdown", d);
    }, 0);
    return () => {
      window.clearTimeout(m), o.removeEventListener("pointerdown", d), o.removeEventListener("click", s.current);
    };
  }, [o, i]), {
    // ensures we check React component tree (not just DOM tree)
    onPointerDownCapture: () => c.current = !0
  };
}
function cA(a, o = globalThis?.document) {
  const i = cl(a), c = f.useRef(!1);
  return f.useEffect(() => {
    const s = (d) => {
      d.target && !c.current && _S(aA, i, { originalEvent: d }, {
        discrete: !1
      });
    };
    return o.addEventListener("focusin", s), () => o.removeEventListener("focusin", s);
  }, [o, i]), {
    onFocusCapture: () => c.current = !0,
    onBlurCapture: () => c.current = !1
  };
}
function Wy() {
  const a = new CustomEvent(kd);
  document.dispatchEvent(a);
}
function _S(a, o, i, { discrete: c }) {
  const s = i.originalEvent.target, d = new CustomEvent(a, { bubbles: !1, cancelable: !0, detail: i });
  o && s.addEventListener(a, o, { once: !0 }), c ? ES(s, d) : s.dispatchEvent(d);
}
var yd = 0;
function uA() {
  f.useEffect(() => {
    const a = document.querySelectorAll("[data-radix-focus-guard]");
    return document.body.insertAdjacentElement("afterbegin", a[0] ?? eb()), document.body.insertAdjacentElement("beforeend", a[1] ?? eb()), yd++, () => {
      yd === 1 && document.querySelectorAll("[data-radix-focus-guard]").forEach((o) => o.remove()), yd--;
    };
  }, []);
}
function eb() {
  const a = document.createElement("span");
  return a.setAttribute("data-radix-focus-guard", ""), a.tabIndex = 0, a.style.outline = "none", a.style.opacity = "0", a.style.position = "fixed", a.style.pointerEvents = "none", a;
}
var bd = "focusScope.autoFocusOnMount", Sd = "focusScope.autoFocusOnUnmount", tb = { bubbles: !1, cancelable: !0 }, sA = "FocusScope", OS = f.forwardRef((a, o) => {
  const {
    loop: i = !1,
    trapped: c = !1,
    onMountAutoFocus: s,
    onUnmountAutoFocus: d,
    ...m
  } = a, [v, y] = f.useState(null), g = cl(s), b = cl(d), h = f.useRef(null), E = Gt(o, (w) => y(w)), x = f.useRef({
    paused: !1,
    pause() {
      this.paused = !0;
    },
    resume() {
      this.paused = !1;
    }
  }).current;
  f.useEffect(() => {
    if (c) {
      let w = function(R) {
        if (x.paused || !v) return;
        const N = R.target;
        v.contains(N) ? h.current = N : Il(h.current, { select: !0 });
      }, C = function(R) {
        if (x.paused || !v) return;
        const N = R.relatedTarget;
        N !== null && (v.contains(N) || Il(h.current, { select: !0 }));
      }, _ = function(R) {
        if (document.activeElement === document.body)
          for (const q of R)
            q.removedNodes.length > 0 && Il(v);
      };
      document.addEventListener("focusin", w), document.addEventListener("focusout", C);
      const A = new MutationObserver(_);
      return v && A.observe(v, { childList: !0, subtree: !0 }), () => {
        document.removeEventListener("focusin", w), document.removeEventListener("focusout", C), A.disconnect();
      };
    }
  }, [c, v, x.paused]), f.useEffect(() => {
    if (v) {
      lb.add(x);
      const w = document.activeElement;
      if (!v.contains(w)) {
        const _ = new CustomEvent(bd, tb);
        v.addEventListener(bd, g), v.dispatchEvent(_), _.defaultPrevented || (fA(hA(RS(v)), { select: !0 }), document.activeElement === w && Il(v));
      }
      return () => {
        v.removeEventListener(bd, g), setTimeout(() => {
          const _ = new CustomEvent(Sd, tb);
          v.addEventListener(Sd, b), v.dispatchEvent(_), _.defaultPrevented || Il(w ?? document.body, { select: !0 }), v.removeEventListener(Sd, b), lb.remove(x);
        }, 0);
      };
    }
  }, [v, g, b, x]);
  const T = f.useCallback(
    (w) => {
      if (!i && !c || x.paused) return;
      const C = w.key === "Tab" && !w.altKey && !w.ctrlKey && !w.metaKey, _ = document.activeElement;
      if (C && _) {
        const A = w.currentTarget, [R, N] = dA(A);
        R && N ? !w.shiftKey && _ === N ? (w.preventDefault(), i && Il(R, { select: !0 })) : w.shiftKey && _ === R && (w.preventDefault(), i && Il(N, { select: !0 })) : _ === A && w.preventDefault();
      }
    },
    [i, c, x.paused]
  );
  return /* @__PURE__ */ U.jsx(Mt.div, { tabIndex: -1, ...m, ref: E, onKeyDown: T });
});
OS.displayName = sA;
function fA(a, { select: o = !1 } = {}) {
  const i = document.activeElement;
  for (const c of a)
    if (Il(c, { select: o }), document.activeElement !== i) return;
}
function dA(a) {
  const o = RS(a), i = nb(o, a), c = nb(o.reverse(), a);
  return [i, c];
}
function RS(a) {
  const o = [], i = document.createTreeWalker(a, NodeFilter.SHOW_ELEMENT, {
    acceptNode: (c) => {
      const s = c.tagName === "INPUT" && c.type === "hidden";
      return c.disabled || c.hidden || s ? NodeFilter.FILTER_SKIP : c.tabIndex >= 0 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
    }
  });
  for (; i.nextNode(); ) o.push(i.currentNode);
  return o;
}
function nb(a, o) {
  for (const i of a)
    if (!mA(i, { upTo: o })) return i;
}
function mA(a, { upTo: o }) {
  if (getComputedStyle(a).visibility === "hidden") return !0;
  for (; a; ) {
    if (o !== void 0 && a === o) return !1;
    if (getComputedStyle(a).display === "none") return !0;
    a = a.parentElement;
  }
  return !1;
}
function vA(a) {
  return a instanceof HTMLInputElement && "select" in a;
}
function Il(a, { select: o = !1 } = {}) {
  if (a && a.focus) {
    const i = document.activeElement;
    a.focus({ preventScroll: !0 }), a !== i && vA(a) && o && a.select();
  }
}
var lb = pA();
function pA() {
  let a = [];
  return {
    add(o) {
      const i = a[0];
      o !== i && i?.pause(), a = ab(a, o), a.unshift(o);
    },
    remove(o) {
      a = ab(a, o), a[0]?.resume();
    }
  };
}
function ab(a, o) {
  const i = [...a], c = i.indexOf(o);
  return c !== -1 && i.splice(c, 1), i;
}
function hA(a) {
  return a.filter((o) => o.tagName !== "A");
}
var gA = Fl[" useId ".trim().toString()] || (() => {
}), yA = 0;
function Pd(a) {
  const [o, i] = f.useState(gA());
  return Ql(() => {
    i((c) => c ?? String(yA++));
  }, [a]), a || (o ? `radix-${o}` : "");
}
var bA = "Arrow", AS = f.forwardRef((a, o) => {
  const { children: i, width: c = 10, height: s = 5, ...d } = a;
  return /* @__PURE__ */ U.jsx(
    Mt.svg,
    {
      ...d,
      ref: o,
      width: c,
      height: s,
      viewBox: "0 0 30 10",
      preserveAspectRatio: "none",
      children: a.asChild ? i : /* @__PURE__ */ U.jsx("polygon", { points: "0,0 30,0 15,10" })
    }
  );
});
AS.displayName = bA;
var SA = AS;
function EA(a) {
  const [o, i] = f.useState(void 0);
  return Ql(() => {
    if (a) {
      i({ width: a.offsetWidth, height: a.offsetHeight });
      const c = new ResizeObserver((s) => {
        if (!Array.isArray(s) || !s.length)
          return;
        const d = s[0];
        let m, v;
        if ("borderBoxSize" in d) {
          const y = d.borderBoxSize, g = Array.isArray(y) ? y[0] : y;
          m = g.inlineSize, v = g.blockSize;
        } else
          m = a.offsetWidth, v = a.offsetHeight;
        i({ width: m, height: v });
      });
      return c.observe(a, { box: "border-box" }), () => c.unobserve(a);
    } else
      i(void 0);
  }, [a]), o;
}
var Cm = "Popper", [NS, MS] = Zr(Cm), [CA, DS] = NS(Cm), zS = (a) => {
  const { __scopePopper: o, children: i } = a, [c, s] = f.useState(null);
  return /* @__PURE__ */ U.jsx(CA, { scope: o, anchor: c, onAnchorChange: s, children: i });
};
zS.displayName = Cm;
var US = "PopperAnchor", jS = f.forwardRef(
  (a, o) => {
    const { __scopePopper: i, virtualRef: c, ...s } = a, d = DS(US, i), m = f.useRef(null), v = Gt(o, m), y = f.useRef(null);
    return f.useEffect(() => {
      const g = y.current;
      y.current = c?.current || m.current, g !== y.current && d.onAnchorChange(y.current);
    }), c ? null : /* @__PURE__ */ U.jsx(Mt.div, { ...s, ref: v });
  }
);
jS.displayName = US;
var xm = "PopperContent", [xA, wA] = NS(xm), LS = f.forwardRef(
  (a, o) => {
    const {
      __scopePopper: i,
      side: c = "bottom",
      sideOffset: s = 0,
      align: d = "center",
      alignOffset: m = 0,
      arrowPadding: v = 0,
      avoidCollisions: y = !0,
      collisionBoundary: g = [],
      collisionPadding: b = 0,
      sticky: h = "partial",
      hideWhenDetached: E = !1,
      updatePositionStrategy: x = "optimized",
      onPlaced: T,
      ...w
    } = a, C = DS(xm, i), [_, A] = f.useState(null), R = Gt(o, (ne) => A(ne)), [N, q] = f.useState(null), P = EA(N), B = P?.width ?? 0, z = P?.height ?? 0, Z = c + (d !== "center" ? "-" + d : ""), le = typeof b == "number" ? b : { top: 0, right: 0, bottom: 0, left: 0, ...b }, J = Array.isArray(g) ? g : [g], W = J.length > 0, oe = {
      padding: le,
      boundary: J.filter(_A),
      // with `strategy: 'fixed'`, this is the only way to get it to respect boundaries
      altBoundary: W
    }, { refs: re, floatingStyles: ae, placement: L, isPositioned: ee, middlewareData: F } = _0({
      // default to `fixed` strategy so users don't have to pick and we also avoid focus scroll issues
      strategy: "fixed",
      placement: Z,
      whileElementsMounted: (...ne) => w0(...ne, {
        animationFrame: x === "always"
      }),
      elements: {
        reference: C.anchor
      },
      middleware: [
        O0({ mainAxis: s + z, alignmentAxis: m }),
        y && R0({
          mainAxis: !0,
          crossAxis: !1,
          limiter: h === "partial" ? A0() : void 0,
          ...oe
        }),
        y && N0({ ...oe }),
        M0({
          ...oe,
          apply: ({ elements: ne, rects: be, availableWidth: ve, availableHeight: ce }) => {
            const { width: ie, height: se } = be.reference, ye = ne.floating.style;
            ye.setProperty("--radix-popper-available-width", `${ve}px`), ye.setProperty("--radix-popper-available-height", `${ce}px`), ye.setProperty("--radix-popper-anchor-width", `${ie}px`), ye.setProperty("--radix-popper-anchor-height", `${se}px`);
          }
        }),
        N && z0({ element: N, padding: v }),
        OA({ arrowWidth: B, arrowHeight: z }),
        E && D0({ strategy: "referenceHidden", ...oe })
      ]
    }), [$, Y] = kS(L), ge = cl(T);
    Ql(() => {
      ee && ge?.();
    }, [ee, ge]);
    const we = F.arrow?.x, je = F.arrow?.y, M = F.arrow?.centerOffset !== 0, [X, te] = f.useState();
    return Ql(() => {
      _ && te(window.getComputedStyle(_).zIndex);
    }, [_]), /* @__PURE__ */ U.jsx(
      "div",
      {
        ref: re.setFloating,
        "data-radix-popper-content-wrapper": "",
        style: {
          ...ae,
          transform: ee ? ae.transform : "translate(0, -200%)",
          // keep off the page when measuring
          minWidth: "max-content",
          zIndex: X,
          "--radix-popper-transform-origin": [
            F.transformOrigin?.x,
            F.transformOrigin?.y
          ].join(" "),
          // hide the content if using the hide middleware and should be hidden
          // set visibility to hidden and disable pointer events so the UI behaves
          // as if the PopperContent isn't there at all
          ...F.hide?.referenceHidden && {
            visibility: "hidden",
            pointerEvents: "none"
          }
        },
        dir: a.dir,
        children: /* @__PURE__ */ U.jsx(
          xA,
          {
            scope: i,
            placedSide: $,
            onArrowChange: q,
            arrowX: we,
            arrowY: je,
            shouldHideArrow: M,
            children: /* @__PURE__ */ U.jsx(
              Mt.div,
              {
                "data-side": $,
                "data-align": Y,
                ...w,
                ref: R,
                style: {
                  ...w.style,
                  // if the PopperContent hasn't been placed yet (not all measurements done)
                  // we prevent animations so that users's animation don't kick in too early referring wrong sides
                  animation: ee ? void 0 : "none"
                }
              }
            )
          }
        )
      }
    );
  }
);
LS.displayName = xm;
var HS = "PopperArrow", TA = {
  top: "bottom",
  right: "left",
  bottom: "top",
  left: "right"
}, BS = f.forwardRef(function(o, i) {
  const { __scopePopper: c, ...s } = o, d = wA(HS, c), m = TA[d.placedSide];
  return (
    // we have to use an extra wrapper because `ResizeObserver` (used by `useSize`)
    // doesn't report size as we'd expect on SVG elements.
    // it reports their bounding box which is effectively the largest path inside the SVG.
    /* @__PURE__ */ U.jsx(
      "span",
      {
        ref: d.onArrowChange,
        style: {
          position: "absolute",
          left: d.arrowX,
          top: d.arrowY,
          [m]: 0,
          transformOrigin: {
            top: "",
            right: "0 0",
            bottom: "center 0",
            left: "100% 0"
          }[d.placedSide],
          transform: {
            top: "translateY(100%)",
            right: "translateY(50%) rotate(90deg) translateX(-50%)",
            bottom: "rotate(180deg)",
            left: "translateY(50%) rotate(-90deg) translateX(50%)"
          }[d.placedSide],
          visibility: d.shouldHideArrow ? "hidden" : void 0
        },
        children: /* @__PURE__ */ U.jsx(
          SA,
          {
            ...s,
            ref: i,
            style: {
              ...s.style,
              // ensures the element can be measured correctly (mostly for if SVG)
              display: "block"
            }
          }
        )
      }
    )
  );
});
BS.displayName = HS;
function _A(a) {
  return a !== null;
}
var OA = (a) => ({
  name: "transformOrigin",
  options: a,
  fn(o) {
    const { placement: i, rects: c, middlewareData: s } = o, m = s.arrow?.centerOffset !== 0, v = m ? 0 : a.arrowWidth, y = m ? 0 : a.arrowHeight, [g, b] = kS(i), h = { start: "0%", center: "50%", end: "100%" }[b], E = (s.arrow?.x ?? 0) + v / 2, x = (s.arrow?.y ?? 0) + y / 2;
    let T = "", w = "";
    return g === "bottom" ? (T = m ? h : `${E}px`, w = `${-y}px`) : g === "top" ? (T = m ? h : `${E}px`, w = `${c.floating.height + y}px`) : g === "right" ? (T = `${-y}px`, w = m ? h : `${x}px`) : g === "left" && (T = `${c.floating.width + y}px`, w = m ? h : `${x}px`), { data: { x: T, y: w } };
  }
});
function kS(a) {
  const [o, i = "center"] = a.split("-");
  return [o, i];
}
var RA = zS, AA = jS, NA = LS, MA = BS, DA = "Portal", PS = f.forwardRef((a, o) => {
  const { container: i, ...c } = a, [s, d] = f.useState(!1);
  Ql(() => d(!0), []);
  const m = i || s && globalThis?.document?.body;
  return m ? lT.createPortal(/* @__PURE__ */ U.jsx(Mt.div, { ...c, ref: o }), m) : null;
});
PS.displayName = DA;
function zA(a, o) {
  return f.useReducer((i, c) => o[i][c] ?? i, a);
}
var Fr = (a) => {
  const { present: o, children: i } = a, c = UA(o), s = typeof i == "function" ? i({ present: c.isPresent }) : f.Children.only(i), d = Gt(c.ref, jA(s));
  return typeof i == "function" || c.isPresent ? f.cloneElement(s, { ref: d }) : null;
};
Fr.displayName = "Presence";
function UA(a) {
  const [o, i] = f.useState(), c = f.useRef(null), s = f.useRef(a), d = f.useRef("none"), m = a ? "mounted" : "unmounted", [v, y] = zA(m, {
    mounted: {
      UNMOUNT: "unmounted",
      ANIMATION_OUT: "unmountSuspended"
    },
    unmountSuspended: {
      MOUNT: "mounted",
      ANIMATION_END: "unmounted"
    },
    unmounted: {
      MOUNT: "mounted"
    }
  });
  return f.useEffect(() => {
    const g = Gc(c.current);
    d.current = v === "mounted" ? g : "none";
  }, [v]), Ql(() => {
    const g = c.current, b = s.current;
    if (b !== a) {
      const E = d.current, x = Gc(g);
      a ? y("MOUNT") : x === "none" || g?.display === "none" ? y("UNMOUNT") : y(b && E !== x ? "ANIMATION_OUT" : "UNMOUNT"), s.current = a;
    }
  }, [a, y]), Ql(() => {
    if (o) {
      let g;
      const b = o.ownerDocument.defaultView ?? window, h = (x) => {
        const w = Gc(c.current).includes(CSS.escape(x.animationName));
        if (x.target === o && w && (y("ANIMATION_END"), !s.current)) {
          const C = o.style.animationFillMode;
          o.style.animationFillMode = "forwards", g = b.setTimeout(() => {
            o.style.animationFillMode === "forwards" && (o.style.animationFillMode = C);
          });
        }
      }, E = (x) => {
        x.target === o && (d.current = Gc(c.current));
      };
      return o.addEventListener("animationstart", E), o.addEventListener("animationcancel", h), o.addEventListener("animationend", h), () => {
        b.clearTimeout(g), o.removeEventListener("animationstart", E), o.removeEventListener("animationcancel", h), o.removeEventListener("animationend", h);
      };
    } else
      y("ANIMATION_END");
  }, [o, y]), {
    isPresent: ["mounted", "unmountSuspended"].includes(v),
    ref: f.useCallback((g) => {
      c.current = g ? getComputedStyle(g) : null, i(g);
    }, [])
  };
}
function Gc(a) {
  return a?.animationName || "none";
}
function jA(a) {
  let o = Object.getOwnPropertyDescriptor(a.props, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning;
  return i ? a.ref : (o = Object.getOwnPropertyDescriptor(a, "ref")?.get, i = o && "isReactWarning" in o && o.isReactWarning, i ? a.props.ref : a.props.ref || a.ref);
}
var Ed = "rovingFocusGroup.onEntryFocus", LA = { bubbles: !1, cancelable: !0 }, $r = "RovingFocusGroup", [Gd, GS, HA] = CS($r), [BA, IS] = Zr(
  $r,
  [HA]
), [kA, PA] = BA($r), VS = f.forwardRef(
  (a, o) => /* @__PURE__ */ U.jsx(Gd.Provider, { scope: a.__scopeRovingFocusGroup, children: /* @__PURE__ */ U.jsx(Gd.Slot, { scope: a.__scopeRovingFocusGroup, children: /* @__PURE__ */ U.jsx(GA, { ...a, ref: o }) }) })
);
VS.displayName = $r;
var GA = f.forwardRef((a, o) => {
  const {
    __scopeRovingFocusGroup: i,
    orientation: c,
    loop: s = !1,
    dir: d,
    currentTabStopId: m,
    defaultCurrentTabStopId: v,
    onCurrentTabStopIdChange: y,
    onEntryFocus: g,
    preventScrollOnEntryFocus: b = !1,
    ...h
  } = a, E = f.useRef(null), x = Gt(o, E), T = xS(d), [w, C] = SS({
    prop: m,
    defaultProp: v ?? null,
    onChange: y,
    caller: $r
  }), [_, A] = f.useState(!1), R = cl(g), N = GS(i), q = f.useRef(!1), [P, B] = f.useState(0);
  return f.useEffect(() => {
    const z = E.current;
    if (z)
      return z.addEventListener(Ed, R), () => z.removeEventListener(Ed, R);
  }, [R]), /* @__PURE__ */ U.jsx(
    kA,
    {
      scope: i,
      orientation: c,
      dir: T,
      loop: s,
      currentTabStopId: w,
      onItemFocus: f.useCallback(
        (z) => C(z),
        [C]
      ),
      onItemShiftTab: f.useCallback(() => A(!0), []),
      onFocusableItemAdd: f.useCallback(
        () => B((z) => z + 1),
        []
      ),
      onFocusableItemRemove: f.useCallback(
        () => B((z) => z - 1),
        []
      ),
      children: /* @__PURE__ */ U.jsx(
        Mt.div,
        {
          tabIndex: _ || P === 0 ? -1 : 0,
          "data-orientation": c,
          ...h,
          ref: x,
          style: { outline: "none", ...a.style },
          onMouseDown: ze(a.onMouseDown, () => {
            q.current = !0;
          }),
          onFocus: ze(a.onFocus, (z) => {
            const Z = !q.current;
            if (z.target === z.currentTarget && Z && !_) {
              const le = new CustomEvent(Ed, LA);
              if (z.currentTarget.dispatchEvent(le), !le.defaultPrevented) {
                const J = N().filter((L) => L.focusable), W = J.find((L) => L.active), oe = J.find((L) => L.id === w), ae = [W, oe, ...J].filter(
                  Boolean
                ).map((L) => L.ref.current);
                XS(ae, b);
              }
            }
            q.current = !1;
          }),
          onBlur: ze(a.onBlur, () => A(!1))
        }
      )
    }
  );
}), YS = "RovingFocusGroupItem", qS = f.forwardRef(
  (a, o) => {
    const {
      __scopeRovingFocusGroup: i,
      focusable: c = !0,
      active: s = !1,
      tabStopId: d,
      children: m,
      ...v
    } = a, y = Pd(), g = d || y, b = PA(YS, i), h = b.currentTabStopId === g, E = GS(i), { onFocusableItemAdd: x, onFocusableItemRemove: T, currentTabStopId: w } = b;
    return f.useEffect(() => {
      if (c)
        return x(), () => T();
    }, [c, x, T]), /* @__PURE__ */ U.jsx(
      Gd.ItemSlot,
      {
        scope: i,
        id: g,
        focusable: c,
        active: s,
        children: /* @__PURE__ */ U.jsx(
          Mt.span,
          {
            tabIndex: h ? 0 : -1,
            "data-orientation": b.orientation,
            ...v,
            ref: o,
            onMouseDown: ze(a.onMouseDown, (C) => {
              c ? b.onItemFocus(g) : C.preventDefault();
            }),
            onFocus: ze(a.onFocus, () => b.onItemFocus(g)),
            onKeyDown: ze(a.onKeyDown, (C) => {
              if (C.key === "Tab" && C.shiftKey) {
                b.onItemShiftTab();
                return;
              }
              if (C.target !== C.currentTarget) return;
              const _ = YA(C, b.orientation, b.dir);
              if (_ !== void 0) {
                if (C.metaKey || C.ctrlKey || C.altKey || C.shiftKey) return;
                C.preventDefault();
                let R = E().filter((N) => N.focusable).map((N) => N.ref.current);
                if (_ === "last") R.reverse();
                else if (_ === "prev" || _ === "next") {
                  _ === "prev" && R.reverse();
                  const N = R.indexOf(C.currentTarget);
                  R = b.loop ? qA(R, N + 1) : R.slice(N + 1);
                }
                setTimeout(() => XS(R));
              }
            }),
            children: typeof m == "function" ? m({ isCurrentTabStop: h, hasTabStop: w != null }) : m
          }
        )
      }
    );
  }
);
qS.displayName = YS;
var IA = {
  ArrowLeft: "prev",
  ArrowUp: "prev",
  ArrowRight: "next",
  ArrowDown: "next",
  PageUp: "first",
  Home: "first",
  PageDown: "last",
  End: "last"
};
function VA(a, o) {
  return o !== "rtl" ? a : a === "ArrowLeft" ? "ArrowRight" : a === "ArrowRight" ? "ArrowLeft" : a;
}
function YA(a, o, i) {
  const c = VA(a.key, i);
  if (!(o === "vertical" && ["ArrowLeft", "ArrowRight"].includes(c)) && !(o === "horizontal" && ["ArrowUp", "ArrowDown"].includes(c)))
    return IA[c];
}
function XS(a, o = !1) {
  const i = document.activeElement;
  for (const c of a)
    if (c === i || (c.focus({ preventScroll: o }), document.activeElement !== i)) return;
}
function qA(a, o) {
  return a.map((i, c) => a[(o + c) % a.length]);
}
var XA = VS, KA = qS, Id = ["Enter", " "], QA = ["ArrowDown", "PageUp", "Home"], KS = ["ArrowUp", "PageDown", "End"], ZA = [...QA, ...KS], FA = {
  ltr: [...Id, "ArrowRight"],
  rtl: [...Id, "ArrowLeft"]
}, $A = {
  ltr: ["ArrowLeft"],
  rtl: ["ArrowRight"]
}, Jr = "Menu", [Yr, JA, WA] = CS(Jr), [Ua, QS] = Zr(Jr, [
  WA,
  MS,
  IS
]), hu = MS(), ZS = IS(), [eN, ja] = Ua(Jr), [tN, Wr] = Ua(Jr), FS = (a) => {
  const { __scopeMenu: o, open: i = !1, children: c, dir: s, onOpenChange: d, modal: m = !0 } = a, v = hu(o), [y, g] = f.useState(null), b = f.useRef(!1), h = cl(d), E = xS(s);
  return f.useEffect(() => {
    const x = () => {
      b.current = !0, document.addEventListener("pointerdown", T, { capture: !0, once: !0 }), document.addEventListener("pointermove", T, { capture: !0, once: !0 });
    }, T = () => b.current = !1;
    return document.addEventListener("keydown", x, { capture: !0 }), () => {
      document.removeEventListener("keydown", x, { capture: !0 }), document.removeEventListener("pointerdown", T, { capture: !0 }), document.removeEventListener("pointermove", T, { capture: !0 });
    };
  }, []), /* @__PURE__ */ U.jsx(RA, { ...v, children: /* @__PURE__ */ U.jsx(
    eN,
    {
      scope: o,
      open: i,
      onOpenChange: h,
      content: y,
      onContentChange: g,
      children: /* @__PURE__ */ U.jsx(
        tN,
        {
          scope: o,
          onClose: f.useCallback(() => h(!1), [h]),
          isUsingKeyboardRef: b,
          dir: E,
          modal: m,
          children: c
        }
      )
    }
  ) });
};
FS.displayName = Jr;
var nN = "MenuAnchor", wm = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, ...c } = a, s = hu(i);
    return /* @__PURE__ */ U.jsx(AA, { ...s, ...c, ref: o });
  }
);
wm.displayName = nN;
var Tm = "MenuPortal", [lN, $S] = Ua(Tm, {
  forceMount: void 0
}), JS = (a) => {
  const { __scopeMenu: o, forceMount: i, children: c, container: s } = a, d = ja(Tm, o);
  return /* @__PURE__ */ U.jsx(lN, { scope: o, forceMount: i, children: /* @__PURE__ */ U.jsx(Fr, { present: i || d.open, children: /* @__PURE__ */ U.jsx(PS, { asChild: !0, container: s, children: c }) }) });
};
JS.displayName = Tm;
var dn = "MenuContent", [aN, _m] = Ua(dn), WS = f.forwardRef(
  (a, o) => {
    const i = $S(dn, a.__scopeMenu), { forceMount: c = i.forceMount, ...s } = a, d = ja(dn, a.__scopeMenu), m = Wr(dn, a.__scopeMenu);
    return /* @__PURE__ */ U.jsx(Yr.Provider, { scope: a.__scopeMenu, children: /* @__PURE__ */ U.jsx(Fr, { present: c || d.open, children: /* @__PURE__ */ U.jsx(Yr.Slot, { scope: a.__scopeMenu, children: m.modal ? /* @__PURE__ */ U.jsx(oN, { ...s, ref: o }) : /* @__PURE__ */ U.jsx(rN, { ...s, ref: o }) }) }) });
  }
), oN = f.forwardRef(
  (a, o) => {
    const i = ja(dn, a.__scopeMenu), c = f.useRef(null), s = Gt(o, c);
    return f.useEffect(() => {
      const d = c.current;
      if (d) return dm(d);
    }, []), /* @__PURE__ */ U.jsx(
      Om,
      {
        ...a,
        ref: s,
        trapFocus: i.open,
        disableOutsidePointerEvents: i.open,
        disableOutsideScroll: !0,
        onFocusOutside: ze(
          a.onFocusOutside,
          (d) => d.preventDefault(),
          { checkForDefaultPrevented: !1 }
        ),
        onDismiss: () => i.onOpenChange(!1)
      }
    );
  }
), rN = f.forwardRef((a, o) => {
  const i = ja(dn, a.__scopeMenu);
  return /* @__PURE__ */ U.jsx(
    Om,
    {
      ...a,
      ref: o,
      trapFocus: !1,
      disableOutsidePointerEvents: !1,
      disableOutsideScroll: !1,
      onDismiss: () => i.onOpenChange(!1)
    }
  );
}), iN = /* @__PURE__ */ eu("MenuContent.ScrollLock"), Om = f.forwardRef(
  (a, o) => {
    const {
      __scopeMenu: i,
      loop: c = !1,
      trapFocus: s,
      onOpenAutoFocus: d,
      onCloseAutoFocus: m,
      disableOutsidePointerEvents: v,
      onEntryFocus: y,
      onEscapeKeyDown: g,
      onPointerDownOutside: b,
      onFocusOutside: h,
      onInteractOutside: E,
      onDismiss: x,
      disableOutsideScroll: T,
      ...w
    } = a, C = ja(dn, i), _ = Wr(dn, i), A = hu(i), R = ZS(i), N = JA(i), [q, P] = f.useState(null), B = f.useRef(null), z = Gt(o, B, C.onContentChange), Z = f.useRef(0), le = f.useRef(""), J = f.useRef(0), W = f.useRef(null), oe = f.useRef("right"), re = f.useRef(0), ae = T ? du : f.Fragment, L = T ? { as: iN, allowPinchZoom: !0 } : void 0, ee = ($) => {
      const Y = le.current + $, ge = N().filter((ne) => !ne.disabled), we = document.activeElement, je = ge.find((ne) => ne.ref.current === we)?.textValue, M = ge.map((ne) => ne.textValue), X = bN(M, Y, je), te = ge.find((ne) => ne.textValue === X)?.ref.current;
      (function ne(be) {
        le.current = be, window.clearTimeout(Z.current), be !== "" && (Z.current = window.setTimeout(() => ne(""), 1e3));
      })(Y), te && setTimeout(() => te.focus());
    };
    f.useEffect(() => () => window.clearTimeout(Z.current), []), uA();
    const F = f.useCallback(($) => oe.current === W.current?.side && EN($, W.current?.area), []);
    return /* @__PURE__ */ U.jsx(
      aN,
      {
        scope: i,
        searchRef: le,
        onItemEnter: f.useCallback(
          ($) => {
            F($) && $.preventDefault();
          },
          [F]
        ),
        onItemLeave: f.useCallback(
          ($) => {
            F($) || (B.current?.focus(), P(null));
          },
          [F]
        ),
        onTriggerLeave: f.useCallback(
          ($) => {
            F($) && $.preventDefault();
          },
          [F]
        ),
        pointerGraceTimerRef: J,
        onPointerGraceIntentChange: f.useCallback(($) => {
          W.current = $;
        }, []),
        children: /* @__PURE__ */ U.jsx(ae, { ...L, children: /* @__PURE__ */ U.jsx(
          OS,
          {
            asChild: !0,
            trapped: s,
            onMountAutoFocus: ze(d, ($) => {
              $.preventDefault(), B.current?.focus({ preventScroll: !0 });
            }),
            onUnmountAutoFocus: m,
            children: /* @__PURE__ */ U.jsx(
              TS,
              {
                asChild: !0,
                disableOutsidePointerEvents: v,
                onEscapeKeyDown: g,
                onPointerDownOutside: b,
                onFocusOutside: h,
                onInteractOutside: E,
                onDismiss: x,
                children: /* @__PURE__ */ U.jsx(
                  XA,
                  {
                    asChild: !0,
                    ...R,
                    dir: _.dir,
                    orientation: "vertical",
                    loop: c,
                    currentTabStopId: q,
                    onCurrentTabStopIdChange: P,
                    onEntryFocus: ze(y, ($) => {
                      _.isUsingKeyboardRef.current || $.preventDefault();
                    }),
                    preventScrollOnEntryFocus: !0,
                    children: /* @__PURE__ */ U.jsx(
                      NA,
                      {
                        role: "menu",
                        "aria-orientation": "vertical",
                        "data-state": pE(C.open),
                        "data-radix-menu-content": "",
                        dir: _.dir,
                        ...A,
                        ...w,
                        ref: z,
                        style: { outline: "none", ...w.style },
                        onKeyDown: ze(w.onKeyDown, ($) => {
                          const ge = $.target.closest("[data-radix-menu-content]") === $.currentTarget, we = $.ctrlKey || $.altKey || $.metaKey, je = $.key.length === 1;
                          ge && ($.key === "Tab" && $.preventDefault(), !we && je && ee($.key));
                          const M = B.current;
                          if ($.target !== M || !ZA.includes($.key)) return;
                          $.preventDefault();
                          const te = N().filter((ne) => !ne.disabled).map((ne) => ne.ref.current);
                          KS.includes($.key) && te.reverse(), gN(te);
                        }),
                        onBlur: ze(a.onBlur, ($) => {
                          $.currentTarget.contains($.target) || (window.clearTimeout(Z.current), le.current = "");
                        }),
                        onPointerMove: ze(
                          a.onPointerMove,
                          qr(($) => {
                            const Y = $.target, ge = re.current !== $.clientX;
                            if ($.currentTarget.contains(Y) && ge) {
                              const we = $.clientX > re.current ? "right" : "left";
                              oe.current = we, re.current = $.clientX;
                            }
                          })
                        )
                      }
                    )
                  }
                )
              }
            )
          }
        ) })
      }
    );
  }
);
WS.displayName = dn;
var cN = "MenuGroup", Rm = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, ...c } = a;
    return /* @__PURE__ */ U.jsx(Mt.div, { role: "group", ...c, ref: o });
  }
);
Rm.displayName = cN;
var uN = "MenuLabel", eE = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, ...c } = a;
    return /* @__PURE__ */ U.jsx(Mt.div, { ...c, ref: o });
  }
);
eE.displayName = uN;
var tu = "MenuItem", ob = "menu.itemSelect", gu = f.forwardRef(
  (a, o) => {
    const { disabled: i = !1, onSelect: c, ...s } = a, d = f.useRef(null), m = Wr(tu, a.__scopeMenu), v = _m(tu, a.__scopeMenu), y = Gt(o, d), g = f.useRef(!1), b = () => {
      const h = d.current;
      if (!i && h) {
        const E = new CustomEvent(ob, { bubbles: !0, cancelable: !0 });
        h.addEventListener(ob, (x) => c?.(x), { once: !0 }), ES(h, E), E.defaultPrevented ? g.current = !1 : m.onClose();
      }
    };
    return /* @__PURE__ */ U.jsx(
      tE,
      {
        ...s,
        ref: y,
        disabled: i,
        onClick: ze(a.onClick, b),
        onPointerDown: (h) => {
          a.onPointerDown?.(h), g.current = !0;
        },
        onPointerUp: ze(a.onPointerUp, (h) => {
          g.current || h.currentTarget?.click();
        }),
        onKeyDown: ze(a.onKeyDown, (h) => {
          const E = v.searchRef.current !== "";
          i || E && h.key === " " || Id.includes(h.key) && (h.currentTarget.click(), h.preventDefault());
        })
      }
    );
  }
);
gu.displayName = tu;
var tE = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, disabled: c = !1, textValue: s, ...d } = a, m = _m(tu, i), v = ZS(i), y = f.useRef(null), g = Gt(o, y), [b, h] = f.useState(!1), [E, x] = f.useState("");
    return f.useEffect(() => {
      const T = y.current;
      T && x((T.textContent ?? "").trim());
    }, [d.children]), /* @__PURE__ */ U.jsx(
      Yr.ItemSlot,
      {
        scope: i,
        disabled: c,
        textValue: s ?? E,
        children: /* @__PURE__ */ U.jsx(KA, { asChild: !0, ...v, focusable: !c, children: /* @__PURE__ */ U.jsx(
          Mt.div,
          {
            role: "menuitem",
            "data-highlighted": b ? "" : void 0,
            "aria-disabled": c || void 0,
            "data-disabled": c ? "" : void 0,
            ...d,
            ref: g,
            onPointerMove: ze(
              a.onPointerMove,
              qr((T) => {
                c ? m.onItemLeave(T) : (m.onItemEnter(T), T.defaultPrevented || T.currentTarget.focus({ preventScroll: !0 }));
              })
            ),
            onPointerLeave: ze(
              a.onPointerLeave,
              qr((T) => m.onItemLeave(T))
            ),
            onFocus: ze(a.onFocus, () => h(!0)),
            onBlur: ze(a.onBlur, () => h(!1))
          }
        ) })
      }
    );
  }
), sN = "MenuCheckboxItem", nE = f.forwardRef(
  (a, o) => {
    const { checked: i = !1, onCheckedChange: c, ...s } = a;
    return /* @__PURE__ */ U.jsx(iE, { scope: a.__scopeMenu, checked: i, children: /* @__PURE__ */ U.jsx(
      gu,
      {
        role: "menuitemcheckbox",
        "aria-checked": nu(i) ? "mixed" : i,
        ...s,
        ref: o,
        "data-state": Nm(i),
        onSelect: ze(
          s.onSelect,
          () => c?.(nu(i) ? !0 : !i),
          { checkForDefaultPrevented: !1 }
        )
      }
    ) });
  }
);
nE.displayName = sN;
var lE = "MenuRadioGroup", [fN, dN] = Ua(
  lE,
  { value: void 0, onValueChange: () => {
  } }
), aE = f.forwardRef(
  (a, o) => {
    const { value: i, onValueChange: c, ...s } = a, d = cl(c);
    return /* @__PURE__ */ U.jsx(fN, { scope: a.__scopeMenu, value: i, onValueChange: d, children: /* @__PURE__ */ U.jsx(Rm, { ...s, ref: o }) });
  }
);
aE.displayName = lE;
var oE = "MenuRadioItem", rE = f.forwardRef(
  (a, o) => {
    const { value: i, ...c } = a, s = dN(oE, a.__scopeMenu), d = i === s.value;
    return /* @__PURE__ */ U.jsx(iE, { scope: a.__scopeMenu, checked: d, children: /* @__PURE__ */ U.jsx(
      gu,
      {
        role: "menuitemradio",
        "aria-checked": d,
        ...c,
        ref: o,
        "data-state": Nm(d),
        onSelect: ze(
          c.onSelect,
          () => s.onValueChange?.(i),
          { checkForDefaultPrevented: !1 }
        )
      }
    ) });
  }
);
rE.displayName = oE;
var Am = "MenuItemIndicator", [iE, mN] = Ua(
  Am,
  { checked: !1 }
), cE = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, forceMount: c, ...s } = a, d = mN(Am, i);
    return /* @__PURE__ */ U.jsx(
      Fr,
      {
        present: c || nu(d.checked) || d.checked === !0,
        children: /* @__PURE__ */ U.jsx(
          Mt.span,
          {
            ...s,
            ref: o,
            "data-state": Nm(d.checked)
          }
        )
      }
    );
  }
);
cE.displayName = Am;
var vN = "MenuSeparator", uE = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, ...c } = a;
    return /* @__PURE__ */ U.jsx(
      Mt.div,
      {
        role: "separator",
        "aria-orientation": "horizontal",
        ...c,
        ref: o
      }
    );
  }
);
uE.displayName = vN;
var pN = "MenuArrow", sE = f.forwardRef(
  (a, o) => {
    const { __scopeMenu: i, ...c } = a, s = hu(i);
    return /* @__PURE__ */ U.jsx(MA, { ...s, ...c, ref: o });
  }
);
sE.displayName = pN;
var hN = "MenuSub", [lD, fE] = Ua(hN), kr = "MenuSubTrigger", dE = f.forwardRef(
  (a, o) => {
    const i = ja(kr, a.__scopeMenu), c = Wr(kr, a.__scopeMenu), s = fE(kr, a.__scopeMenu), d = _m(kr, a.__scopeMenu), m = f.useRef(null), { pointerGraceTimerRef: v, onPointerGraceIntentChange: y } = d, g = { __scopeMenu: a.__scopeMenu }, b = f.useCallback(() => {
      m.current && window.clearTimeout(m.current), m.current = null;
    }, []);
    return f.useEffect(() => b, [b]), f.useEffect(() => {
      const h = v.current;
      return () => {
        window.clearTimeout(h), y(null);
      };
    }, [v, y]), /* @__PURE__ */ U.jsx(wm, { asChild: !0, ...g, children: /* @__PURE__ */ U.jsx(
      tE,
      {
        id: s.triggerId,
        "aria-haspopup": "menu",
        "aria-expanded": i.open,
        "aria-controls": s.contentId,
        "data-state": pE(i.open),
        ...a,
        ref: pu(o, s.onTriggerChange),
        onClick: (h) => {
          a.onClick?.(h), !(a.disabled || h.defaultPrevented) && (h.currentTarget.focus(), i.open || i.onOpenChange(!0));
        },
        onPointerMove: ze(
          a.onPointerMove,
          qr((h) => {
            d.onItemEnter(h), !h.defaultPrevented && !a.disabled && !i.open && !m.current && (d.onPointerGraceIntentChange(null), m.current = window.setTimeout(() => {
              i.onOpenChange(!0), b();
            }, 100));
          })
        ),
        onPointerLeave: ze(
          a.onPointerLeave,
          qr((h) => {
            b();
            const E = i.content?.getBoundingClientRect();
            if (E) {
              const x = i.content?.dataset.side, T = x === "right", w = T ? -5 : 5, C = E[T ? "left" : "right"], _ = E[T ? "right" : "left"];
              d.onPointerGraceIntentChange({
                area: [
                  // Apply a bleed on clientX to ensure that our exit point is
                  // consistently within polygon bounds
                  { x: h.clientX + w, y: h.clientY },
                  { x: C, y: E.top },
                  { x: _, y: E.top },
                  { x: _, y: E.bottom },
                  { x: C, y: E.bottom }
                ],
                side: x
              }), window.clearTimeout(v.current), v.current = window.setTimeout(
                () => d.onPointerGraceIntentChange(null),
                300
              );
            } else {
              if (d.onTriggerLeave(h), h.defaultPrevented) return;
              d.onPointerGraceIntentChange(null);
            }
          })
        ),
        onKeyDown: ze(a.onKeyDown, (h) => {
          const E = d.searchRef.current !== "";
          a.disabled || E && h.key === " " || FA[c.dir].includes(h.key) && (i.onOpenChange(!0), i.content?.focus(), h.preventDefault());
        })
      }
    ) });
  }
);
dE.displayName = kr;
var mE = "MenuSubContent", vE = f.forwardRef(
  (a, o) => {
    const i = $S(dn, a.__scopeMenu), { forceMount: c = i.forceMount, ...s } = a, d = ja(dn, a.__scopeMenu), m = Wr(dn, a.__scopeMenu), v = fE(mE, a.__scopeMenu), y = f.useRef(null), g = Gt(o, y);
    return /* @__PURE__ */ U.jsx(Yr.Provider, { scope: a.__scopeMenu, children: /* @__PURE__ */ U.jsx(Fr, { present: c || d.open, children: /* @__PURE__ */ U.jsx(Yr.Slot, { scope: a.__scopeMenu, children: /* @__PURE__ */ U.jsx(
      Om,
      {
        id: v.contentId,
        "aria-labelledby": v.triggerId,
        ...s,
        ref: g,
        align: "start",
        side: m.dir === "rtl" ? "left" : "right",
        disableOutsidePointerEvents: !1,
        disableOutsideScroll: !1,
        trapFocus: !1,
        onOpenAutoFocus: (b) => {
          m.isUsingKeyboardRef.current && y.current?.focus(), b.preventDefault();
        },
        onCloseAutoFocus: (b) => b.preventDefault(),
        onFocusOutside: ze(a.onFocusOutside, (b) => {
          b.target !== v.trigger && d.onOpenChange(!1);
        }),
        onEscapeKeyDown: ze(a.onEscapeKeyDown, (b) => {
          m.onClose(), b.preventDefault();
        }),
        onKeyDown: ze(a.onKeyDown, (b) => {
          const h = b.currentTarget.contains(b.target), E = $A[m.dir].includes(b.key);
          h && E && (d.onOpenChange(!1), v.trigger?.focus(), b.preventDefault());
        })
      }
    ) }) }) });
  }
);
vE.displayName = mE;
function pE(a) {
  return a ? "open" : "closed";
}
function nu(a) {
  return a === "indeterminate";
}
function Nm(a) {
  return nu(a) ? "indeterminate" : a ? "checked" : "unchecked";
}
function gN(a) {
  const o = document.activeElement;
  for (const i of a)
    if (i === o || (i.focus(), document.activeElement !== o)) return;
}
function yN(a, o) {
  return a.map((i, c) => a[(o + c) % a.length]);
}
function bN(a, o, i) {
  const s = o.length > 1 && Array.from(o).every((g) => g === o[0]) ? o[0] : o, d = i ? a.indexOf(i) : -1;
  let m = yN(a, Math.max(d, 0));
  s.length === 1 && (m = m.filter((g) => g !== i));
  const y = m.find(
    (g) => g.toLowerCase().startsWith(s.toLowerCase())
  );
  return y !== i ? y : void 0;
}
function SN(a, o) {
  const { x: i, y: c } = a;
  let s = !1;
  for (let d = 0, m = o.length - 1; d < o.length; m = d++) {
    const v = o[d], y = o[m], g = v.x, b = v.y, h = y.x, E = y.y;
    b > c != E > c && i < (h - g) * (c - b) / (E - b) + g && (s = !s);
  }
  return s;
}
function EN(a, o) {
  if (!o) return !1;
  const i = { x: a.clientX, y: a.clientY };
  return SN(i, o);
}
function qr(a) {
  return (o) => o.pointerType === "mouse" ? a(o) : void 0;
}
var CN = FS, xN = wm, wN = JS, TN = WS, _N = Rm, ON = eE, RN = gu, AN = nE, NN = aE, MN = rE, DN = cE, zN = uE, UN = sE, jN = dE, LN = vE, yu = "DropdownMenu", [HN] = Zr(
  yu,
  [QS]
), Dt = QS(), [BN, hE] = HN(yu), gE = (a) => {
  const {
    __scopeDropdownMenu: o,
    children: i,
    dir: c,
    open: s,
    defaultOpen: d,
    onOpenChange: m,
    modal: v = !0
  } = a, y = Dt(o), g = f.useRef(null), [b, h] = SS({
    prop: s,
    defaultProp: d ?? !1,
    onChange: m,
    caller: yu
  });
  return /* @__PURE__ */ U.jsx(
    BN,
    {
      scope: o,
      triggerId: Pd(),
      triggerRef: g,
      contentId: Pd(),
      open: b,
      onOpenChange: h,
      onOpenToggle: f.useCallback(() => h((E) => !E), [h]),
      modal: v,
      children: /* @__PURE__ */ U.jsx(CN, { ...y, open: b, onOpenChange: h, dir: c, modal: v, children: i })
    }
  );
};
gE.displayName = yu;
var yE = "DropdownMenuTrigger", bE = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, disabled: c = !1, ...s } = a, d = hE(yE, i), m = Dt(i);
    return /* @__PURE__ */ U.jsx(xN, { asChild: !0, ...m, children: /* @__PURE__ */ U.jsx(
      Mt.button,
      {
        type: "button",
        id: d.triggerId,
        "aria-haspopup": "menu",
        "aria-expanded": d.open,
        "aria-controls": d.open ? d.contentId : void 0,
        "data-state": d.open ? "open" : "closed",
        "data-disabled": c ? "" : void 0,
        disabled: c,
        ...s,
        ref: pu(o, d.triggerRef),
        onPointerDown: ze(a.onPointerDown, (v) => {
          !c && v.button === 0 && v.ctrlKey === !1 && (d.onOpenToggle(), d.open || v.preventDefault());
        }),
        onKeyDown: ze(a.onKeyDown, (v) => {
          c || (["Enter", " "].includes(v.key) && d.onOpenToggle(), v.key === "ArrowDown" && d.onOpenChange(!0), ["Enter", " ", "ArrowDown"].includes(v.key) && v.preventDefault());
        })
      }
    ) });
  }
);
bE.displayName = yE;
var kN = "DropdownMenuPortal", SE = (a) => {
  const { __scopeDropdownMenu: o, ...i } = a, c = Dt(o);
  return /* @__PURE__ */ U.jsx(wN, { ...c, ...i });
};
SE.displayName = kN;
var EE = "DropdownMenuContent", CE = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, ...c } = a, s = hE(EE, i), d = Dt(i), m = f.useRef(!1);
    return /* @__PURE__ */ U.jsx(
      TN,
      {
        id: s.contentId,
        "aria-labelledby": s.triggerId,
        ...d,
        ...c,
        ref: o,
        onCloseAutoFocus: ze(a.onCloseAutoFocus, (v) => {
          m.current || s.triggerRef.current?.focus(), m.current = !1, v.preventDefault();
        }),
        onInteractOutside: ze(a.onInteractOutside, (v) => {
          const y = v.detail.originalEvent, g = y.button === 0 && y.ctrlKey === !0, b = y.button === 2 || g;
          (!s.modal || b) && (m.current = !0);
        }),
        style: {
          ...a.style,
          "--radix-dropdown-menu-content-transform-origin": "var(--radix-popper-transform-origin)",
          "--radix-dropdown-menu-content-available-width": "var(--radix-popper-available-width)",
          "--radix-dropdown-menu-content-available-height": "var(--radix-popper-available-height)",
          "--radix-dropdown-menu-trigger-width": "var(--radix-popper-anchor-width)",
          "--radix-dropdown-menu-trigger-height": "var(--radix-popper-anchor-height)"
        }
      }
    );
  }
);
CE.displayName = EE;
var PN = "DropdownMenuGroup", GN = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
    return /* @__PURE__ */ U.jsx(_N, { ...s, ...c, ref: o });
  }
);
GN.displayName = PN;
var IN = "DropdownMenuLabel", VN = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
    return /* @__PURE__ */ U.jsx(ON, { ...s, ...c, ref: o });
  }
);
VN.displayName = IN;
var YN = "DropdownMenuItem", xE = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
    return /* @__PURE__ */ U.jsx(RN, { ...s, ...c, ref: o });
  }
);
xE.displayName = YN;
var qN = "DropdownMenuCheckboxItem", wE = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(AN, { ...s, ...c, ref: o });
});
wE.displayName = qN;
var XN = "DropdownMenuRadioGroup", TE = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(NN, { ...s, ...c, ref: o });
});
TE.displayName = XN;
var KN = "DropdownMenuRadioItem", _E = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(MN, { ...s, ...c, ref: o });
});
_E.displayName = KN;
var QN = "DropdownMenuItemIndicator", OE = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(DN, { ...s, ...c, ref: o });
});
OE.displayName = QN;
var ZN = "DropdownMenuSeparator", FN = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(zN, { ...s, ...c, ref: o });
});
FN.displayName = ZN;
var $N = "DropdownMenuArrow", JN = f.forwardRef(
  (a, o) => {
    const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
    return /* @__PURE__ */ U.jsx(UN, { ...s, ...c, ref: o });
  }
);
JN.displayName = $N;
var WN = "DropdownMenuSubTrigger", eM = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(jN, { ...s, ...c, ref: o });
});
eM.displayName = WN;
var tM = "DropdownMenuSubContent", nM = f.forwardRef((a, o) => {
  const { __scopeDropdownMenu: i, ...c } = a, s = Dt(i);
  return /* @__PURE__ */ U.jsx(
    LN,
    {
      ...s,
      ...c,
      ref: o,
      style: {
        ...a.style,
        "--radix-dropdown-menu-content-transform-origin": "var(--radix-popper-transform-origin)",
        "--radix-dropdown-menu-content-available-width": "var(--radix-popper-available-width)",
        "--radix-dropdown-menu-content-available-height": "var(--radix-popper-available-height)",
        "--radix-dropdown-menu-trigger-width": "var(--radix-popper-anchor-width)",
        "--radix-dropdown-menu-trigger-height": "var(--radix-popper-anchor-height)"
      }
    }
  );
});
nM.displayName = tM;
var RE = gE, AE = bE, NE = SE, ME = CE, Vd = xE, lM = wE, aM = TE, oM = _E, DE = OE;
const zE = {
  "common.close": "Close",
  "common.retry": "Retry",
  "common.cancel": "Cancel",
  "common.save": "Save",
  "common.previous": "Previous",
  "common.next": "Next",
  "common.loading": "Loading",
  "common.image_failed": "Image could not be loaded",
  "common.show_hide_key": "Show/hide password",
  "ui.field_help": "About {field}"
}, UE = f.createContext((a) => zE[a] ?? a);
function sl() {
  return f.useContext(UE);
}
function rM({
  children: a,
  text: o,
  theme: i,
  locale: c
}) {
  return f.useEffect(() => {
    if (!i) return;
    const s = matchMedia("(prefers-color-scheme: dark)"), d = () => {
      document.documentElement.dataset.theme = i === "system" ? s.matches ? "dark" : "light" : i;
    };
    return d(), s.addEventListener("change", d), () => s.removeEventListener("change", d);
  }, [i]), f.useEffect(() => {
    c && (document.documentElement.lang = c.replace("_", "-"));
  }, [c]), /* @__PURE__ */ f.createElement(UE.Provider, { value: o ?? ((s) => zE[s] ?? s) }, /* @__PURE__ */ f.createElement(UR, { delayDuration: 400 }, a));
}
const iM = (a) => a.replace(/([a-z0-9])([A-Z])/g, "$1-$2").toLowerCase(), jE = (...a) => a.filter((o, i, c) => !!o && o.trim() !== "" && c.indexOf(o) === i).join(" ").trim();
var cM = {
  xmlns: "http://www.w3.org/2000/svg",
  width: 24,
  height: 24,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round"
};
const uM = f.forwardRef(
  ({
    color: a = "currentColor",
    size: o = 24,
    strokeWidth: i = 2,
    absoluteStrokeWidth: c,
    className: s = "",
    children: d,
    iconNode: m,
    ...v
  }, y) => f.createElement(
    "svg",
    {
      ref: y,
      ...cM,
      width: o,
      height: o,
      stroke: a,
      strokeWidth: c ? Number(i) * 24 / Number(o) : i,
      className: jE("lucide", s),
      ...v
    },
    [
      ...m.map(([g, b]) => f.createElement(g, b)),
      ...Array.isArray(d) ? d : [d]
    ]
  )
);
const Sn = (a, o) => {
  const i = f.forwardRef(
    ({ className: c, ...s }, d) => f.createElement(uM, {
      ref: d,
      iconNode: o,
      className: jE(`lucide-${iM(a)}`, c),
      ...s
    })
  );
  return i.displayName = `${a}`, i;
};
const bu = Sn("Check", [["path", { d: "M20 6 9 17l-5-5", key: "1gmf2c" }]]);
const Mm = Sn("ChevronDown", [
  ["path", { d: "m6 9 6 6 6-6", key: "qrunsl" }]
]);
const sM = Sn("ChevronUp", [["path", { d: "m18 15-6-6-6 6", key: "153udz" }]]);
const fM = Sn("CircleAlert", [
  ["circle", { cx: "12", cy: "12", r: "10", key: "1mglay" }],
  ["line", { x1: "12", x2: "12", y1: "8", y2: "12", key: "1pkeuh" }],
  ["line", { x1: "12", x2: "12.01", y1: "16", y2: "16", key: "4dfq90" }]
]);
const dM = Sn("CircleHelp", [
  ["circle", { cx: "12", cy: "12", r: "10", key: "1mglay" }],
  ["path", { d: "M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3", key: "1u773s" }],
  ["path", { d: "M12 17h.01", key: "p32p05" }]
]);
const mM = Sn("EyeOff", [
  [
    "path",
    {
      d: "M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49",
      key: "ct8e1f"
    }
  ],
  ["path", { d: "M14.084 14.158a3 3 0 0 1-4.242-4.242", key: "151rxh" }],
  [
    "path",
    {
      d: "M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143",
      key: "13bj9a"
    }
  ],
  ["path", { d: "m2 2 20 20", key: "1ooewy" }]
]);
const vM = Sn("Eye", [
  [
    "path",
    {
      d: "M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0",
      key: "1nclc0"
    }
  ],
  ["circle", { cx: "12", cy: "12", r: "3", key: "1v7zrd" }]
]);
const pM = Sn("LoaderCircle", [
  ["path", { d: "M21 12a9 9 0 1 1-6.219-8.56", key: "13zald" }]
]);
const hM = Sn("Minus", [["path", { d: "M5 12h14", key: "1ays0h" }]]);
const gM = Sn("Plus", [
  ["path", { d: "M5 12h14", key: "1ays0h" }],
  ["path", { d: "M12 5v14", key: "s699le" }]
]);
const LE = Sn("X", [
  ["path", { d: "M18 6 6 18", key: "1bl5f8" }],
  ["path", { d: "m6 6 12 12", key: "d8bk6v" }]
]);
function yM({
  value: a,
  onChange: o,
  label: i,
  disabled: c,
  placeholder: s
}) {
  const [d, m] = f.useState(!1), v = sl();
  return /* @__PURE__ */ f.createElement("div", { className: "password input-action" }, /* @__PURE__ */ f.createElement(
    Su,
    {
      "aria-label": i,
      type: d ? "text" : "password",
      value: a,
      onChange: (y) => o(y.target.value),
      disabled: c,
      placeholder: s,
      autoComplete: "off"
    }
  ), /* @__PURE__ */ f.createElement(
    NM,
    {
      label: v("common.show_hide_key"),
      disabled: c,
      onClick: () => m(!d)
    },
    d ? /* @__PURE__ */ f.createElement(mM, { size: 14 }) : /* @__PURE__ */ f.createElement(vM, { size: 14 })
  ));
}
function bM({
  value: a,
  options: o,
  onChange: i,
  label: c,
  disabled: s
}) {
  return /* @__PURE__ */ f.createElement(
    TM,
    {
      label: c,
      disabled: s,
      items: o.map((d) => ({
        id: d.value,
        label: d.label,
        disabled: d.disabled,
        checked: a.includes(d.value),
        onSelect: () => i(
          a.includes(d.value) ? a.filter((m) => m !== d.value) : [...a, d.value]
        )
      }))
    }
  );
}
function SM({
  value: a,
  onChange: o,
  min: i = 0,
  max: c = 100,
  step: s = 1,
  label: d,
  disabled: m,
  unit: v
}) {
  return /* @__PURE__ */ f.createElement("div", { className: "rl-slider" }, /* @__PURE__ */ f.createElement(
    "input",
    {
      "aria-label": d,
      type: "range",
      min: i,
      max: c,
      step: s,
      value: a,
      disabled: m,
      onChange: (y) => o(Number(y.target.value))
    }
  ), /* @__PURE__ */ f.createElement(
    Su,
    {
      "aria-label": d,
      type: "number",
      min: i,
      max: c,
      step: s,
      unit: v,
      value: a,
      disabled: m,
      onChange: (y) => {
        y.target.value !== "" && o(Number(y.target.value));
      }
    }
  ));
}
function EM({
  title: a,
  children: o,
  defaultOpen: i = !1
}) {
  const [c, s] = f.useState(i);
  return /* @__PURE__ */ f.createElement(
    "details",
    {
      className: "settings-group",
      open: c,
      onToggle: (d) => s(d.currentTarget.open)
    },
    /* @__PURE__ */ f.createElement("summary", { className: "group-header" }, /* @__PURE__ */ f.createElement(BE, null, a), /* @__PURE__ */ f.createElement(
      Mm,
      {
        size: 16,
        "aria-hidden": "true",
        className: "rl-collapse-arrow"
      }
    )),
    /* @__PURE__ */ f.createElement("div", { className: "group-content" }, o)
  );
}
function CM({
  tabs: a,
  label: o,
  value: i,
  onValueChange: c,
  variant: s = "buttons"
}) {
  const [d, m] = f.useState(a[0]?.id), v = f.useId(), y = i ?? d, g = (h) => {
    m(h), c?.(h);
  }, b = a.some((h) => h.id === y) ? y : a[0]?.id;
  return /* @__PURE__ */ f.createElement("div", null, /* @__PURE__ */ f.createElement(
    "div",
    {
      role: "tablist",
      "aria-label": o,
      className: s === "underline" ? "rl-tabs-underline" : "actions"
    },
    a.map((h, E) => /* @__PURE__ */ f.createElement(
      Tt,
      {
        key: h.id,
        role: "tab",
        id: `${v}-${h.id}`,
        "aria-selected": b === h.id,
        "aria-controls": `${v}-panel-${h.id}`,
        tabIndex: b === h.id ? 0 : -1,
        variant: s === "underline" ? "ghost" : b === h.id ? "primary" : "default",
        onClick: () => g(h.id),
        onKeyDown: (x) => {
          const T = x.key === "ArrowRight" ? (E + 1) % a.length : x.key === "ArrowLeft" ? (E + a.length - 1) % a.length : x.key === "Home" ? 0 : x.key === "End" ? a.length - 1 : -1;
          T >= 0 && (x.preventDefault(), g(a[T].id), document.getElementById(`${v}-${a[T].id}`)?.focus());
        }
      },
      h.label
    ))
  ), a.map((h) => /* @__PURE__ */ f.createElement(
    "div",
    {
      key: h.id,
      role: "tabpanel",
      id: `${v}-panel-${h.id}`,
      "aria-labelledby": `${v}-${h.id}`,
      hidden: b !== h.id
    },
    h.content
  )));
}
function xM({
  value: a,
  total: o,
  label: i
}) {
  return /* @__PURE__ */ f.createElement("label", { className: "rl-stack rl-progress" }, /* @__PURE__ */ f.createElement("span", { className: "rl-progress-label", title: i }, i), /* @__PURE__ */ f.createElement("progress", { "aria-label": i, value: a, max: o || 1 }));
}
function Dm({
  offset: a,
  limit: o,
  total: i,
  onChange: c
}) {
  const s = sl();
  return /* @__PURE__ */ f.createElement("div", { className: "actions" }, /* @__PURE__ */ f.createElement(
    Tt,
    {
      disabled: a === 0,
      onClick: () => c(Math.max(0, a - o))
    },
    s("common.previous")
  ), /* @__PURE__ */ f.createElement("span", null, i ? a + 1 : 0, "–", Math.min(a + o, i), " / ", i), /* @__PURE__ */ f.createElement(
    Tt,
    {
      disabled: a + o >= i,
      onClick: () => c(a + o)
    },
    s("common.next")
  ));
}
const ei = (...a) => Iw(db(a)), Po = f.createContext(void 0), wM = $x("button", {
  variants: {
    variant: {
      default: "button-default",
      primary: "button-primary",
      ghost: "button-ghost",
      danger: "button-danger",
      item: "button-item"
    },
    size: {
      default: "",
      icon: "button-icon",
      small: "button-small",
      large: "button-large"
    }
  },
  defaultVariants: { variant: "default", size: "default" }
});
function Tt({
  className: a,
  variant: o,
  size: i,
  children: c,
  ...s
}) {
  return /* @__PURE__ */ f.createElement(
    "button",
    {
      type: "button",
      className: ei(wM({ variant: o, size: i }), a),
      ...s
    },
    c
  );
}
function TM({
  label: a,
  icon: o,
  items: i,
  disabled: c = !1,
  compact: s = !1
}) {
  const d = f.useRef(null);
  return /* @__PURE__ */ f.createElement(RE, { modal: !1 }, /* @__PURE__ */ f.createElement(AE, { asChild: !0 }, /* @__PURE__ */ f.createElement(
    Tt,
    {
      ref: d,
      className: "dropdown-trigger",
      size: s ? "icon" : void 0,
      "aria-label": s ? a : void 0,
      disabled: c
    },
    o,
    !s && /* @__PURE__ */ f.createElement(f.Fragment, null, /* @__PURE__ */ f.createElement("span", { className: "control-value" }, a), /* @__PURE__ */ f.createElement(zm, null))
  )), /* @__PURE__ */ f.createElement(NE, null, /* @__PURE__ */ f.createElement(
    ME,
    {
      className: "popup-content menu-content",
      align: "end",
      sideOffset: 4,
      collisionPadding: 8,
      onInteractOutside: (m) => {
        d.current?.contains(
          m.detail.originalEvent.target
        ) && m.preventDefault();
      }
    },
    i.map(
      (m) => m.checked === void 0 ? /* @__PURE__ */ f.createElement(
        Vd,
        {
          className: "popup-item menu-item",
          key: m.id,
          disabled: m.disabled,
          onSelect: m.onSelect
        },
        /* @__PURE__ */ f.createElement("span", { className: "control-value", title: m.label }, m.label)
      ) : /* @__PURE__ */ f.createElement(
        lM,
        {
          className: "popup-item menu-item menu-check-item",
          key: m.id,
          disabled: m.disabled,
          checked: m.checked,
          onCheckedChange: m.onSelect,
          onSelect: (v) => v.preventDefault()
        },
        /* @__PURE__ */ f.createElement("span", { className: "popup-check" }, /* @__PURE__ */ f.createElement(DE, null, /* @__PURE__ */ f.createElement(bu, { size: 14 }))),
        /* @__PURE__ */ f.createElement("span", { className: "control-value", title: m.label }, m.label)
      )
    )
  )));
}
function zm() {
  return /* @__PURE__ */ f.createElement(
    Mm,
    {
      className: "dropdown-arrow",
      size: 14,
      strokeWidth: 1.75,
      "aria-hidden": "true"
    }
  );
}
const Su = f.forwardRef(({ unit: a, ...o }, i) => {
  const c = f.useContext(Po), s = f.useRef(null), d = f.useId();
  f.useImperativeHandle(i, () => s.current, []);
  const m = /* @__PURE__ */ f.createElement(
    "input",
    {
      ref: s,
      ...o,
      id: o.id ?? c?.id,
      "aria-labelledby": o["aria-labelledby"] ?? (o["aria-label"] ? void 0 : c && `${c.id}-label`),
      "aria-invalid": o["aria-invalid"] ?? (c?.errorId ? !0 : void 0),
      "aria-describedby": [o["aria-describedby"] ?? c?.descriptionId, a && d].filter(Boolean).join(" ") || void 0,
      className: ei("input", o.className)
    }
  );
  if (o.type !== "number") return m;
  const v = (g) => {
    const b = s.current;
    b.stepUp(g), b.dispatchEvent(new Event("input", { bubbles: !0 })), b.focus();
  }, y = o.value === "" || o.value == null ? void 0 : Number(o.value);
  return /* @__PURE__ */ f.createElement("div", { className: "number-input" }, m, a && /* @__PURE__ */ f.createElement("span", { className: "input-unit", id: d }, a), /* @__PURE__ */ f.createElement("span", { className: "number-stepper" }, [1, -1].map((g) => /* @__PURE__ */ f.createElement(
    Tt,
    {
      key: g,
      variant: "ghost",
      "aria-label": `${o["aria-label"] ?? ""} ${g > 0 ? "+" : "−"}`.trim(),
      disabled: o.disabled || o.readOnly || y !== void 0 && (g > 0 ? o.max !== void 0 && y >= Number(o.max) : o.min !== void 0 && y <= Number(o.min)),
      onClick: () => v(g)
    },
    g > 0 ? /* @__PURE__ */ f.createElement(sM, { size: 12 }) : /* @__PURE__ */ f.createElement(Mm, { size: 12 })
  ))));
});
function _M(a) {
  const o = f.useContext(Po);
  return /* @__PURE__ */ f.createElement(
    "textarea",
    {
      ...a,
      id: a.id ?? o?.id,
      "aria-labelledby": a["aria-labelledby"] ?? (a["aria-label"] ? void 0 : o && `${o.id}-label`),
      "aria-invalid": a["aria-invalid"] ?? (o?.errorId ? !0 : void 0),
      "aria-describedby": a["aria-describedby"] ?? o?.descriptionId,
      className: ei("input textarea", a.className)
    }
  );
}
function OM({
  checked: a,
  onChange: o,
  label: i,
  disabled: c
}) {
  const s = f.useContext(Po);
  return /* @__PURE__ */ f.createElement(
    gT,
    {
      className: "switch",
      id: s?.id,
      "aria-describedby": s?.descriptionId,
      checked: a,
      onCheckedChange: o,
      "aria-label": i,
      disabled: c
    },
    /* @__PURE__ */ f.createElement(bT, { className: "switch-thumb" })
  );
}
function RM({
  value: a,
  onChange: o,
  options: i,
  label: c,
  disabled: s,
  id: d,
  displayValue: m
}) {
  const v = f.useContext(Po);
  return /* @__PURE__ */ f.createElement(
    VO,
    {
      value: a || "__empty",
      onValueChange: (y) => o(y === "__empty" ? "" : y),
      disabled: s
    },
    /* @__PURE__ */ f.createElement(
      qO,
      {
        id: d ?? v?.id,
        "aria-invalid": v?.errorId ? !0 : void 0,
        "aria-describedby": v?.descriptionId,
        "aria-label": c,
        className: "button dropdown-trigger select-trigger"
      },
      /* @__PURE__ */ f.createElement(KO, { className: "control-value" }, m),
      /* @__PURE__ */ f.createElement(QO, null, /* @__PURE__ */ f.createElement(zm, null))
    ),
    /* @__PURE__ */ f.createElement(JO, null, /* @__PURE__ */ f.createElement(
      WO,
      {
        className: "popup-content select-content",
        position: "popper",
        sideOffset: 4,
        collisionPadding: 8
      },
      /* @__PURE__ */ f.createElement(rR, { className: "popup-viewport" }, i.map((y) => /* @__PURE__ */ f.createElement(
        uR,
        {
          key: y.value || "__empty",
          value: y.value || "__empty",
          className: "popup-item select-item",
          disabled: y.disabled,
          textValue: y.label
        },
        /* @__PURE__ */ f.createElement(sR, null, /* @__PURE__ */ f.createElement(
          "span",
          {
            className: "control-value",
            title: [y.label, y.description].filter(Boolean).join(" · ")
          },
          y.label,
          y.description && /* @__PURE__ */ f.createElement("span", { className: "select-option-description" }, y.description)
        )),
        /* @__PURE__ */ f.createElement(dR, { className: "popup-check" }, /* @__PURE__ */ f.createElement(bu, { size: 14 }))
      )))
    ))
  );
}
function AM({
  value: a,
  options: o,
  onSelect: i,
  onAdd: c,
  onRemove: s,
  label: d,
  disabled: m,
  error: v,
  messages: y,
  className: g,
  removeIcon: b = /* @__PURE__ */ f.createElement(hM, { size: 14 }),
  closeOnRemove: h = !1
}) {
  const E = f.useContext(Po), x = f.useRef(null), T = f.useRef(null), w = f.useRef(!1), C = f.useRef(null), _ = "add" in y ? y : void 0, A = f.useId(), [R, N] = f.useState(!1), [q, P] = f.useState(!1), [B, z] = f.useState(""), [Z, le] = f.useState(!1), J = () => {
    P(!1), requestAnimationFrame(() => x.current?.focus());
  }, W = B.trim(), oe = o.some(
    (L) => L.value === W || L.label === W
  ), re = o.find((L) => L.value === a)?.label ?? a, ae = async (L) => {
    le(!0);
    try {
      return await L();
    } finally {
      le(!1);
    }
  };
  return /* @__PURE__ */ f.createElement("div", { className: ei("managed-select", g) }, /* @__PURE__ */ f.createElement(RE, { open: R, onOpenChange: N, modal: !1 }, /* @__PURE__ */ f.createElement(AE, { asChild: !0 }, /* @__PURE__ */ f.createElement(
    "button",
    {
      ref: x,
      type: "button",
      id: A,
      className: "button dropdown-trigger select-trigger",
      "aria-label": d,
      "aria-describedby": E?.descriptionId,
      disabled: m || Z
    },
    /* @__PURE__ */ f.createElement("span", { className: "control-value", title: re }, re || y.choose),
    /* @__PURE__ */ f.createElement(zm, null)
  )), /* @__PURE__ */ f.createElement(NE, null, /* @__PURE__ */ f.createElement(
    ME,
    {
      className: "popup-content menu-content managed-select-content",
      align: "start",
      sideOffset: 4,
      collisionPadding: 8,
      onCloseAutoFocus: (L) => {
        if (w.current)
          L.preventDefault(), w.current = !1, P(!0);
        else if (C.current !== null) {
          L.preventDefault();
          const ee = C.current;
          C.current = null, s(ee);
        }
      }
    },
    /* @__PURE__ */ f.createElement("div", { className: "managed-select-options" }, /* @__PURE__ */ f.createElement(aM, { value: a }, o.map((L) => /* @__PURE__ */ f.createElement("div", { key: L.value, className: "managed-select-row" }, /* @__PURE__ */ f.createElement(
      oM,
      {
        className: "popup-item menu-item",
        value: L.value,
        textValue: L.label ?? L.value,
        disabled: Z || L.disabled,
        onSelect: () => {
          ae(() => i(L.value));
        }
      },
      /* @__PURE__ */ f.createElement(
        "span",
        {
          className: "control-value",
          title: L.label ?? L.value
        },
        L.label ?? L.value
      ),
      /* @__PURE__ */ f.createElement(DE, { className: "popup-check" }, /* @__PURE__ */ f.createElement(bu, { size: 14 }))
    ), L.removable && /* @__PURE__ */ f.createElement("div", { className: "managed-select-action" }, /* @__PURE__ */ f.createElement(
      Vd,
      {
        asChild: !0,
        textValue: `${y.remove} ${L.label ?? L.value}`,
        disabled: Z,
        onSelect: (ee) => {
          h ? C.current = L.value : (ee.preventDefault(), ae(() => s(L.value)));
        }
      },
      /* @__PURE__ */ f.createElement(
        "button",
        {
          type: "button",
          className: "popup-item managed-select-remove",
          "aria-label": `${y.remove} ${L.label ?? L.value}`
        },
        b
      )
    )))))),
    c && _ && /* @__PURE__ */ f.createElement(
      Vd,
      {
        className: "popup-item managed-select-add",
        disabled: Z,
        onSelect: () => {
          z(""), w.current = !0;
        }
      },
      /* @__PURE__ */ f.createElement(gM, { size: 14 }),
      /* @__PURE__ */ f.createElement("span", null, _.add)
    )
  ))), v && !q && /* @__PURE__ */ f.createElement("small", { role: "alert", className: "error-text" }, v), c && _ && /* @__PURE__ */ f.createElement(
    jM,
    {
      open: q,
      onOpenChange: (L) => {
        Z || (L ? P(!0) : J());
      },
      title: _.title,
      initialFocus: T
    },
    /* @__PURE__ */ f.createElement(
      "form",
      {
        className: "managed-select-form",
        onSubmit: (L) => {
          L.preventDefault(), !(!W || oe || Z) && ae(() => c(W)).then((ee) => {
            ee && J();
          });
        }
      },
      /* @__PURE__ */ f.createElement(
        kE,
        {
          label: _.value,
          error: oe ? _.exists : v
        },
        /* @__PURE__ */ f.createElement(
          Su,
          {
            ref: T,
            autoFocus: !0,
            disabled: Z,
            value: B,
            onChange: (L) => z(L.target.value)
          }
        )
      ),
      /* @__PURE__ */ f.createElement("div", { className: "dialog-footer" }, /* @__PURE__ */ f.createElement(
        Tt,
        {
          disabled: Z,
          onClick: () => {
            J();
          }
        },
        _.cancel
      ), /* @__PURE__ */ f.createElement(
        Tt,
        {
          type: "submit",
          variant: "primary",
          disabled: !W || oe || Z
        },
        _.add
      ))
    )
  ));
}
function HE({
  label: a,
  children: o,
  openOnClick: i = !1
}) {
  const [c, s] = f.useState(!1), d = f.useRef(!1), m = f.useCallback(() => {
    d.current = !1, s(!1);
  }, []);
  return f.useEffect(() => (m(), window.addEventListener("blur", m), document.addEventListener("visibilitychange", m), () => {
    window.removeEventListener("blur", m), document.removeEventListener("visibilitychange", m);
  }), [a, m]), /* @__PURE__ */ f.createElement(
    LR,
    {
      open: c,
      onOpenChange: (v) => s(v && d.current),
      disableHoverableContent: !0
    },
    /* @__PURE__ */ f.createElement(
      HR,
      {
        asChild: !0,
        onPointerEnter: (v) => {
          d.current = v.pointerType !== "touch";
        },
        onPointerLeave: m,
        onPointerDown: m,
        onPointerCancel: m,
        onClick: i ? (v) => {
          v.preventDefault(), d.current = !0, s(!0);
        } : m,
        onBlur: m,
        onFocus: (v) => {
          d.current = v.currentTarget.matches(":focus-visible"), d.current || v.preventDefault();
        }
      },
      o
    ),
    /* @__PURE__ */ f.createElement(PR, null, /* @__PURE__ */ f.createElement(GR, { className: "tooltip", sideOffset: 6 }, a))
  );
}
function NM({
  label: a,
  children: o,
  ...i
}) {
  return /* @__PURE__ */ f.createElement(HE, { label: a }, /* @__PURE__ */ f.createElement(Tt, { variant: "ghost", size: "icon", "aria-label": a, ...i }, o));
}
function MM({ label: a, help: o }) {
  const i = sl();
  return /* @__PURE__ */ f.createElement(HE, { label: o, openOnClick: !0 }, /* @__PURE__ */ f.createElement(
    Tt,
    {
      variant: "ghost",
      size: "icon",
      className: "field-help",
      "aria-label": i("ui.field_help").replace("{field}", a)
    },
    /* @__PURE__ */ f.createElement(dM, { size: 14 })
  ));
}
function BE({ children: a }) {
  return /* @__PURE__ */ f.createElement("h2", { className: "section-title" }, a);
}
function DM({
  title: a,
  description: o,
  children: i,
  actions: c
}) {
  return /* @__PURE__ */ f.createElement("section", { className: "settings-group" }, /* @__PURE__ */ f.createElement("div", { className: "group-header" }, /* @__PURE__ */ f.createElement("div", { className: "group-heading" }, /* @__PURE__ */ f.createElement(BE, null, a), o && /* @__PURE__ */ f.createElement("p", null, o)), c), /* @__PURE__ */ f.createElement("div", { className: "group-content" }, i));
}
function kE({
  label: a,
  hint: o,
  help: i,
  children: c,
  error: s,
  wide: d = !1
}) {
  const m = f.useId();
  return /* @__PURE__ */ f.createElement("div", { className: ei("field", d && "field-wide") }, /* @__PURE__ */ f.createElement("div", { className: "field-label", id: i ? void 0 : `${m}-label` }, i ? /* @__PURE__ */ f.createElement("div", { className: "field-label-heading" }, /* @__PURE__ */ f.createElement("span", { id: `${m}-label` }, a), /* @__PURE__ */ f.createElement(MM, { label: a, help: i })) : /* @__PURE__ */ f.createElement("span", null, a), o && /* @__PURE__ */ f.createElement("small", { id: `${m}-hint` }, o)), /* @__PURE__ */ f.createElement(
    Po.Provider,
    {
      value: {
        id: m,
        errorId: s ? `${m}-error` : void 0,
        descriptionId: [o && `${m}-hint`, s && `${m}-error`].filter(Boolean).join(" ") || void 0
      }
    },
    /* @__PURE__ */ f.createElement("div", { className: "field-control" }, c, s && /* @__PURE__ */ f.createElement("small", { id: `${m}-error`, role: "alert", className: "error-text" }, s))
  ));
}
function PE() {
  return /* @__PURE__ */ f.createElement("div", { className: "loading" }, /* @__PURE__ */ f.createElement(pM, { size: 20, className: "spin" }));
}
function Zl(a) {
  return /* @__PURE__ */ f.createElement(zM, { key: a.message, ...a });
}
function zM({
  message: a,
  retry: o,
  onDismiss: i
}) {
  const c = sl(), [s, d] = f.useState(!1);
  return s ? null : /* @__PURE__ */ f.createElement("div", { className: "error-state", role: "alert" }, /* @__PURE__ */ f.createElement(fM, { size: 18, "aria-hidden": "true" }), /* @__PURE__ */ f.createElement("span", { className: "feedback-message" }, a), o && /* @__PURE__ */ f.createElement(Tt, { onClick: o }, c("common.retry")), /* @__PURE__ */ f.createElement(
    Tt,
    {
      variant: "ghost",
      size: "icon",
      "aria-label": c("common.close"),
      title: c("common.close"),
      onClick: () => {
        d(!0), i?.();
      }
    },
    /* @__PURE__ */ f.createElement(LE, { size: 16, "aria-hidden": "true" })
  ));
}
function UM(a) {
  return /* @__PURE__ */ f.createElement("span", { className: "checkbox-control" }, /* @__PURE__ */ f.createElement("input", { ...a, type: "checkbox" }), /* @__PURE__ */ f.createElement(bu, { size: 12, "aria-hidden": "true" }));
}
function jM({
  open: a,
  onOpenChange: o,
  title: i,
  description: c,
  children: s,
  footer: d,
  initialFocus: m,
  className: v,
  dismissible: y = !0
}) {
  const g = sl();
  return /* @__PURE__ */ f.createElement(gR, { open: a, onOpenChange: (b) => {
    (b || y) && o(b);
  } }, /* @__PURE__ */ f.createElement(bR, null, /* @__PURE__ */ f.createElement(SR, { className: "dialog-overlay" }), /* @__PURE__ */ f.createElement(
    xR,
    {
      className: ["dialog-content", v].filter(Boolean).join(" "),
      onEscapeKeyDown: (b) => {
        y || b.preventDefault();
      },
      onPointerDownOutside: (b) => {
        y || b.preventDefault();
      },
      onInteractOutside: (b) => {
        y || b.preventDefault();
      },
      onOpenAutoFocus: (b) => {
        m?.current && (b.preventDefault(), m.current.focus());
      }
    },
    /* @__PURE__ */ f.createElement("div", { className: "dialog-heading" }, /* @__PURE__ */ f.createElement(_R, null, i), /* @__PURE__ */ f.createElement(AR, { asChild: !0 }, /* @__PURE__ */ f.createElement(
      Tt,
      {
        variant: "ghost",
        size: "icon",
        "aria-label": g("common.close"),
        disabled: !y
      },
      /* @__PURE__ */ f.createElement(LE, { size: 16 })
    ))),
    /* @__PURE__ */ f.createElement(
      OR,
      {
        className: c ? "muted" : "sr-only"
      },
      c || i
    ),
    s,
    d && /* @__PURE__ */ f.createElement("div", { className: "dialog-footer" }, d)
  )));
}
const rb = {
  en_US: {
    "common.close": "Close",
    "common.retry": "Retry",
    "common.cancel": "Cancel",
    "common.save": "Save",
    "common.previous": "Previous",
    "common.next": "Next",
    "common.show_hide_key": "Show/hide key",
    "sdk.add": "Add option",
    "sdk.remove": "Remove",
    "sdk.exists": "Option already exists",
    "sdk.choose": "Choose",
    "sdk.source": "Source",
    "sdk.translation": "Translation",
    "sdk.locate": "Locate",
    "sdk.preview": "Preview changes",
    "sdk.apply": "Apply selected",
    "sdk.idle": "Ready",
    "sdk.running": "Running",
    "sdk.cancelling": "Cancelling",
    "sdk.completed": "Completed",
    "sdk.cancelled": "Cancelled",
    "sdk.failed": "Failed"
  },
  ja_JP: {
    "common.close": "閉じる",
    "common.retry": "再試行",
    "common.cancel": "キャンセル",
    "common.save": "保存",
    "common.previous": "前へ",
    "common.next": "次へ",
    "common.show_hide_key": "パスワードを表示／非表示",
    "sdk.add": "項目を追加",
    "sdk.remove": "削除",
    "sdk.exists": "項目は既に存在します",
    "sdk.choose": "選択",
    "sdk.source": "原文",
    "sdk.translation": "翻訳",
    "sdk.locate": "移動",
    "sdk.preview": "変更をプレビュー",
    "sdk.apply": "選択した変更を適用",
    "sdk.idle": "準備完了",
    "sdk.running": "実行中",
    "sdk.cancelling": "キャンセル中",
    "sdk.completed": "完了",
    "sdk.cancelled": "キャンセル済み",
    "sdk.failed": "失敗"
  },
  ko_KR: {
    "common.close": "닫기",
    "common.retry": "재시도",
    "common.cancel": "취소",
    "common.save": "저장",
    "common.previous": "이전",
    "common.next": "다음",
    "common.show_hide_key": "비밀번호 표시/숨기기",
    "sdk.add": "항목 추가",
    "sdk.remove": "삭제",
    "sdk.exists": "이미 있는 항목입니다",
    "sdk.choose": "선택",
    "sdk.source": "원문",
    "sdk.translation": "번역",
    "sdk.locate": "이동",
    "sdk.preview": "변경 미리 보기",
    "sdk.apply": "선택한 변경 적용",
    "sdk.idle": "준비",
    "sdk.running": "실행 중",
    "sdk.cancelling": "취소 중",
    "sdk.completed": "완료",
    "sdk.cancelled": "취소됨",
    "sdk.failed": "실패"
  },
  ru_RU: {
    "common.close": "Закрыть",
    "common.retry": "Повторить",
    "common.cancel": "Отмена",
    "common.save": "Сохранить",
    "common.previous": "Назад",
    "common.next": "Далее",
    "common.show_hide_key": "Показать/скрыть пароль",
    "sdk.add": "Добавить вариант",
    "sdk.remove": "Удалить",
    "sdk.exists": "Вариант уже существует",
    "sdk.choose": "Выберите",
    "sdk.source": "Оригинал",
    "sdk.translation": "Перевод",
    "sdk.locate": "Перейти",
    "sdk.preview": "Просмотр изменений",
    "sdk.apply": "Применить выбранное",
    "sdk.idle": "Готово",
    "sdk.running": "Выполняется",
    "sdk.cancelling": "Отмена…",
    "sdk.completed": "Завершено",
    "sdk.cancelled": "Отменено",
    "sdk.failed": "Ошибка"
  },
  zh_CN: {
    "common.close": "关闭",
    "common.retry": "重试",
    "common.cancel": "取消",
    "common.save": "保存",
    "common.previous": "上一页",
    "common.next": "下一页",
    "common.show_hide_key": "显示/隐藏密钥",
    "sdk.add": "添加选项",
    "sdk.remove": "删除",
    "sdk.exists": "选项已存在",
    "sdk.choose": "请选择",
    "sdk.source": "原文",
    "sdk.translation": "译文",
    "sdk.locate": "定位",
    "sdk.preview": "预览修改",
    "sdk.apply": "应用所选修改",
    "sdk.idle": "就绪",
    "sdk.running": "运行中",
    "sdk.cancelling": "正在取消",
    "sdk.completed": "已完成",
    "sdk.cancelled": "已取消",
    "sdk.failed": "失败"
  },
  zh_TW: {
    "common.close": "關閉",
    "common.retry": "重試",
    "common.cancel": "取消",
    "common.save": "儲存",
    "common.previous": "上一頁",
    "common.next": "下一頁",
    "common.show_hide_key": "顯示/隱藏密碼",
    "sdk.add": "新增選項",
    "sdk.remove": "刪除",
    "sdk.exists": "選項已存在",
    "sdk.choose": "請選擇",
    "sdk.source": "原文",
    "sdk.translation": "譯文",
    "sdk.locate": "定位",
    "sdk.preview": "預覽修改",
    "sdk.apply": "套用所選修改",
    "sdk.idle": "就緒",
    "sdk.running": "執行中",
    "sdk.cancelling": "正在取消",
    "sdk.completed": "已完成",
    "sdk.cancelled": "已取消",
    "sdk.failed": "失敗"
  }
}, LM = (a) => rb[a] ?? rb.en_US, HM = f.lazy(
  () => Promise.resolve().then(() => ZM).then((a) => ({
    default: a.DataTable
  }))
);
function Yd(a, o) {
  return a?.game_id === o?.game_id && a?.target_lang === o?.target_lang && a?.generation === o?.generation;
}
const ib = /* @__PURE__ */ new Map(), GE = f.createContext(null), cb = {
  id: "",
  state: "idle",
  progress: 0,
  total: 0,
  message: ""
};
function ta() {
  const a = f.useContext(GE);
  if (!a) throw new Error("PluginProvider is required");
  return a;
}
function BM({
  children: a,
  host: o = Fx,
  definition: i,
  registerSave: c,
  draftKey: s
}) {
  const [d] = f.useState(() => {
    const J = s ? ib.get(s) : void 0, W = { fields: { ...J?.fields }, options: { ...J?.options } };
    return s && ib.set(s, W), W;
  }), m = f.useRef(!0);
  f.useEffect(() => (m.current = !0, () => {
    m.current = !1;
  }), []);
  const [v, y] = f.useState(), [g, b] = f.useState(i), [h, E] = f.useState({
    values: {},
    options: {}
  }), [x, T] = f.useState(""), [w, C] = f.useState(cb), _ = f.useRef(d.fields), A = f.useRef(d.options), R = f.useRef(void 0), N = f.useRef(null), q = i ?? g, P = f.useRef(void 0), B = f.useCallback(async () => {
    const J = await o.settings.get();
    m.current && E({
      values: { ...J.values, ..._.current },
      options: { ...J.options, ...A.current }
    });
  }, [o]), z = f.useCallback(() => {
    if (clearTimeout(R.current), !m.current) return Promise.resolve(!1);
    if (N.current) return N.current;
    const J = async () => {
      for (; Object.keys(_.current).length || Object.keys(A.current).length; ) {
        const W = { ..._.current }, oe = { ...A.current };
        try {
          const re = await o.settings.patch(W, oe);
          if (!m.current) return !1;
          for (const [ae, L] of Object.entries(W))
            _.current[ae] === L && delete _.current[ae];
          for (const [ae, L] of Object.entries(oe))
            A.current[ae] === L && delete A.current[ae];
          E({
            values: { ...re.values, ..._.current },
            options: { ...re.options, ...A.current }
          }), T("");
        } catch (re) {
          return m.current && T(String(re)), !1;
        }
      }
      return !0;
    };
    return N.current = J().finally(() => {
      N.current = null;
    }), N.current;
  }, [o]), Z = f.useCallback(
    (J, W = {}) => {
      Object.assign(_.current, J), Object.assign(A.current, W), E((oe) => ({
        values: { ...oe.values, ...J },
        options: { ...oe.options, ...W }
      })), clearTimeout(R.current), R.current = setTimeout(() => {
        z();
      }, 600);
    },
    [z]
  );
  f.useEffect(() => (c?.(z), () => {
    c?.(null), clearTimeout(R.current);
  }), [c, z]), f.useEffect(() => {
    if (!v || c) return;
    let J = !1, W = !1, oe, re;
    return o.onPrepare(z).then((ae) => {
      J ? ae() : re = ae;
    }).catch((ae) => T(String(ae))), o.onClose(async () => {
      if (!W) {
        W = !0;
        try {
          const ae = await z();
          return ae && await o.close(), ae;
        } catch (ae) {
          return T(String(ae)), !1;
        } finally {
          W = !1;
        }
      }
    }).then(async (ae) => {
      if (J) {
        ae();
        return;
      }
      oe = ae, await o.guardClose(!0);
    }).catch((ae) => T(String(ae))), () => {
      J = !0, oe?.(), re?.(), o.guardClose(!1).catch(() => {
      });
    };
  }, [o, !!v, c, z]), f.useEffect(() => {
    let J = !1;
    const W = [], oe = (re) => {
      J ? re() : W.push(re);
    };
    return (async () => {
      const re = i ?? await o.describe();
      if (J) return;
      b(re);
      const ae = re.panel.capabilities;
      if (ae.includes("settings.read") && await B(), ae.includes("commands.run")) {
        const L = await o.tasks.get();
        J || C(L);
      }
      oe(
        await o.followTheme((L) => {
          J || (P.current = L, y(L));
        })
      ), oe(
        await o.subscribe((L) => {
          if (!J) {
            if (L.method === "task") {
              const ee = L.params;
              (!ee.scope || Yd(ee.scope, P.current?.scope)) && C(ee);
            }
            L.method === "settings" && ae.includes("settings.read") && B().catch((ee) => T(String(ee)));
          }
        })
      );
    })().catch((re) => {
      J || T(String(re));
    }), () => {
      J = !0, W.forEach((re) => re());
    };
  }, [o, B]), f.useEffect(() => {
    v && C(
      (J) => J.scope && !Yd(J.scope, v.scope) ? cb : J
    );
  }, [
    v?.scope.game_id,
    v?.scope.target_lang,
    v?.scope.generation
  ]);
  const le = LM(v?.locale ?? "en_US");
  return /* @__PURE__ */ f.createElement(rM, { locale: v?.locale, text: (J) => le[J] ?? J }, x && /* @__PURE__ */ f.createElement(Zl, { message: x, retry: () => {
    z();
  } }), !v || !q ? !x && /* @__PURE__ */ f.createElement(PE, null) : /* @__PURE__ */ f.createElement(
    GE.Provider,
    {
      value: {
        host: o,
        context: v,
        definition: q,
        settings: h,
        change: Z,
        flush: z,
        error: x,
        task: w,
        setTask: C
      }
    },
    a
  ));
}
function kM() {
  const { host: a, context: o, flush: i, task: c, setTask: s } = ta(), d = f.useRef(o.scope);
  return d.current = o.scope, {
    task: c,
    run: async (m, v) => {
      if (!await i()) return !1;
      const y = await a.commands.run(m, v);
      return y.scope && !Yd(y.scope, d.current) ? !1 : (s(
        (g) => g.id === y.id && g.state !== "idle" ? g : y
      ), !0);
    },
    cancel: async () => s(await a.tasks.cancel(c.id))
  };
}
function PM(a = 0, o = "") {
  const { host: i, context: c } = ta(), [s, d] = f.useState({
    entries: [],
    total: 0
  }), [m, v] = f.useState(""), [y, g] = f.useReducer((h) => h + 1, 0), b = JSON.stringify(c.scope);
  return f.useEffect(() => {
    let h = !1, E;
    return i.subscribe((x) => {
      !h && x.method === "texts" && JSON.stringify(x.params) === b && g();
    }).then((x) => {
      h ? x() : E = x;
    }), () => {
      h = !0, E?.();
    };
  }, [i, b]), f.useEffect(() => {
    let h = !0;
    return d({ entries: [], total: 0 }), i.texts.query({ offset: a, limit: 200, search: o }).then(
      (E) => {
        h && (d(E), v(""));
      },
      (E) => {
        h && v(String(E));
      }
    ), () => {
      h = !1;
    };
  }, [i, b, a, o, y]), { ...s, error: m };
}
function GM() {
  const { host: a, context: o } = ta(), [i, c] = f.useState(), [s, d] = f.useState(!1), m = f.useRef(!1), v = JSON.stringify(o.scope), y = f.useRef(v);
  return y.current = v, f.useEffect(() => c(void 0), [v]), {
    preview: i,
    busy: s,
    prepare: async (g) => {
      if (!m.current) {
        m.current = !0, d(!0);
        try {
          const b = y.current, h = await a.changes.preview(g);
          y.current === b && c(h);
        } finally {
          m.current = !1, d(!1);
        }
      }
    },
    commit: async (g) => {
      if (!(!i || m.current)) {
        m.current = !0, d(!0);
        try {
          await a.changes.commit(i.id, g), c(void 0);
        } finally {
          m.current = !1, d(!1);
        }
      }
    }
  };
}
function IM({
  field: a,
  value: o,
  onChange: i,
  options: c = [],
  onOptionsChange: s,
  disabled: d
}) {
  const m = sl(), v = a.label ?? a.name ?? a.id, y = (a.options ?? []).map(
    (g) => typeof g == "string" ? { label: g, value: g } : g
  );
  return a.type === "boolean" ? /* @__PURE__ */ f.createElement(
    OM,
    {
      label: v,
      checked: !!o,
      onChange: i,
      disabled: d
    }
  ) : a.type === "choice" ? /* @__PURE__ */ f.createElement(
    RM,
    {
      label: v,
      value: String(o ?? ""),
      options: y,
      onChange: i,
      disabled: d
    }
  ) : a.type === "multiselect" ? /* @__PURE__ */ f.createElement(
    bM,
    {
      label: v,
      value: Array.isArray(o) ? o : [],
      options: y,
      onChange: i,
      disabled: d
    }
  ) : a.type === "password" ? /* @__PURE__ */ f.createElement(
    yM,
    {
      label: v,
      value: String(o ?? ""),
      onChange: i,
      disabled: d
    }
  ) : a.type === "textarea" ? /* @__PURE__ */ f.createElement(
    _M,
    {
      "aria-label": v,
      value: String(o ?? ""),
      onChange: (g) => i(g.target.value),
      disabled: d
    }
  ) : a.type === "slider" ? /* @__PURE__ */ f.createElement(
    SM,
    {
      label: v,
      value: Number(o ?? 0),
      min: a.min,
      max: a.max,
      step: a.step,
      onChange: i,
      disabled: d
    }
  ) : a.type === "managed_choice" ? /* @__PURE__ */ f.createElement(
    AM,
    {
      label: v,
      value: String(o ?? ""),
      disabled: d,
      options: [
        ...y.map((g) => ({ ...g, removable: !1 })),
        ...c.filter((g) => !y.some((b) => b.value === g)).map((g) => ({ value: g, removable: !0 }))
      ],
      onSelect: async (g) => (i(g), !0),
      onAdd: async (g) => (s?.([...c, g], g), !0),
      onRemove: async (g) => {
        const b = c.filter((h) => h !== g);
        return s?.(
          b,
          o === g ? y[0]?.value ?? b[0] ?? "" : String(o)
        ), !0;
      },
      messages: {
        add: m("sdk.add"),
        remove: m("sdk.remove"),
        value: v,
        exists: m("sdk.exists"),
        choose: m("sdk.choose"),
        title: m("sdk.add"),
        cancel: m("common.cancel")
      }
    }
  ) : /* @__PURE__ */ f.createElement(
    Su,
    {
      "aria-label": v,
      type: ["integer", "number"].includes(a.type) ? "number" : "text",
      value: String(o ?? ""),
      min: a.min,
      max: a.max,
      step: a.type === "integer" ? 1 : a.step ?? "any",
      disabled: d,
      onChange: (g) => i(
        ["integer", "number"].includes(a.type) && g.target.value !== "" ? Number(g.target.value) : g.target.value
      )
    }
  );
}
function IE({ rows: a }) {
  const { host: o, definition: i } = ta(), c = sl(), [s, d] = f.useState("");
  return /* @__PURE__ */ f.createElement(f.Fragment, null, /* @__PURE__ */ f.createElement(f.Suspense, { fallback: /* @__PURE__ */ f.createElement(PE, null) }, /* @__PURE__ */ f.createElement(
    HM,
    {
      rows: a,
      rowKey: (m) => m.id,
      columns: [
        {
          id: "source",
          label: c("sdk.source"),
          render: (m) => m.source
        },
        {
          id: "translation",
          label: c("sdk.translation"),
          render: (m) => m.translation
        },
        ...i.panel.capabilities.includes("texts.read") ? [
          {
            id: "locate",
            label: "",
            render: (m) => /* @__PURE__ */ f.createElement(
              Tt,
              {
                onClick: () => {
                  o.texts.locate(m.id).catch((v) => d(String(v)));
                }
              },
              c("sdk.locate")
            )
          }
        ] : []
      ]
    }
  )), s && /* @__PURE__ */ f.createElement(Zl, { message: s }));
}
function VM() {
  const [a, o] = f.useState(0), i = PM(a);
  return /* @__PURE__ */ f.createElement(f.Fragment, null, /* @__PURE__ */ f.createElement(IE, { rows: i.entries }), /* @__PURE__ */ f.createElement(
    Dm,
    {
      offset: a,
      limit: 200,
      total: i.total,
      onChange: o
    }
  ), i.error && /* @__PURE__ */ f.createElement(Zl, { message: i.error }));
}
function YM() {
  const { host: a, task: o } = ta(), [i, c] = f.useState(0), [s, d] = f.useState([]), [m, v] = f.useState(0), [y, g] = f.useState("");
  return f.useEffect(() => {
    let b = !0;
    return a.tasks.results(o.id, i).then(
      (h) => {
        b && (d(h.entries), v(h.total));
      },
      (h) => {
        b && g(String(h));
      }
    ), () => {
      b = !1;
    };
  }, [a, o.id, i]), /* @__PURE__ */ f.createElement(f.Fragment, null, y && /* @__PURE__ */ f.createElement(Zl, { message: y }), /* @__PURE__ */ f.createElement(IE, { rows: s }), /* @__PURE__ */ f.createElement(
    Dm,
    {
      offset: i,
      limit: 200,
      total: m,
      onChange: c
    }
  ));
}
function qM() {
  const { host: a, task: o } = ta(), [i, c] = f.useState(0), [s, d] = f.useState({
    entries: [],
    total: 0
  }), [m, v] = f.useState("");
  return f.useEffect(() => {
    let y = !0;
    return a.tasks.results(o.id, i).then(
      (g) => {
        y && d(g);
      },
      (g) => {
        y && v(String(g));
      }
    ), () => {
      y = !1;
    };
  }, [a, o.id, i]), /* @__PURE__ */ f.createElement(f.Fragment, null, m && /* @__PURE__ */ f.createElement(Zl, { message: m }), /* @__PURE__ */ f.createElement(XM, { key: i, results: s.entries }), /* @__PURE__ */ f.createElement(
    Dm,
    {
      offset: i,
      limit: 200,
      total: s.total,
      onChange: c
    }
  ));
}
function XM({ results: a }) {
  const { definition: o } = ta(), { preview: i, busy: c, prepare: s, commit: d } = GM(), [m, v] = f.useState(""), [y, g] = f.useState([]), b = sl();
  return /* @__PURE__ */ f.createElement("div", { className: "rl-stack" }, /* @__PURE__ */ f.createElement(
    Tt,
    {
      disabled: c,
      onClick: () => {
        g([]), s(a).catch((h) => v(String(h)));
      }
    },
    b("sdk.preview")
  ), i && /* @__PURE__ */ f.createElement(f.Fragment, null, /* @__PURE__ */ f.createElement("div", { className: "rl-virtual" }, i.entries.map((h) => /* @__PURE__ */ f.createElement("label", { key: h.id, className: "rl-row" }, /* @__PURE__ */ f.createElement(
    UM,
    {
      "aria-label": h.source,
      disabled: !h.valid,
      checked: y.includes(h.id),
      onChange: (E) => g(
        E.target.checked ? [...y, h.id] : y.filter((x) => x !== h.id)
      )
    }
  ), /* @__PURE__ */ f.createElement("span", null, h.source), /* @__PURE__ */ f.createElement("span", null, h.translation)))), /* @__PURE__ */ f.createElement(
    Tt,
    {
      disabled: c || !y.length || !o.panel.capabilities.includes("changes.write"),
      onClick: () => {
        d(y).catch((h) => v(String(h)));
      }
    },
    b("sdk.apply")
  )), m && /* @__PURE__ */ f.createElement(Zl, { message: m }));
}
function KM() {
  const { definition: a, settings: o, change: i, task: c } = ta(), s = kM(), d = sl(), [m, v] = f.useState({}), [y, g] = f.useState(""), b = (T) => {
    g(""), T().catch((w) => g(String(w)));
  }, h = (T) => ({
    ...Object.fromEntries(
      (a.commands.find((w) => w.id === T)?.inputs ?? []).map((w) => [w.id, w.default])
    ),
    ...m[T]
  }), E = (T) => JSON.stringify(
    (T.source === "inputs" ? h(T.command ?? a.panel.command ?? "") : o.values)?.[T.field]
  ) === JSON.stringify(T.equals), x = (T, w = !1) => T.map((C, _) => {
    if (C.visibleWhen && !E(C.visibleWhen)) return null;
    const A = C.id ?? `${C.type}-${_}`, R = C.label ?? "", N = w || (C.disabledWhen ? E(C.disabledWhen) : !1), q = x(C.children ?? [], N), P = C.command ?? a.panel.command ?? "", B = c.state === "running" || c.state === "cancelling";
    switch (C.type) {
      case "group":
        return /* @__PURE__ */ f.createElement(DM, { key: A, title: R }, q);
      case "row":
      case "column":
        return /* @__PURE__ */ f.createElement(
          "div",
          {
            key: A,
            className: C.type === "row" ? "rl-row" : "rl-stack"
          },
          q
        );
      case "collapse":
        return /* @__PURE__ */ f.createElement(EM, { key: A, title: R }, q);
      case "tabs":
        return /* @__PURE__ */ f.createElement(
          CM,
          {
            key: A,
            label: R,
            tabs: (C.children ?? []).filter((z) => !z.visibleWhen || E(z.visibleWhen)).map((z, Z) => ({
              id: z.id ?? String(Z),
              label: z.label ?? "",
              content: x(
                z.children ?? [],
                N || !!(z.disabledWhen && E(z.disabledWhen))
              )
            }))
          }
        );
      case "field": {
        const z = C.source !== "inputs", Z = (z ? a.settings : a.commands.find((W) => W.id === P)?.inputs ?? []).find((W) => W.id === C.field);
        if (!Z) return null;
        const le = z ? Z.id : `${P}:${Z.id}`, J = (z ? o.values : h(P))?.[Z.id] ?? Z.default ?? (Z.type === "multiselect" ? [] : Z.type === "boolean" ? !1 : "");
        return /* @__PURE__ */ f.createElement(
          kE,
          {
            key: A,
            label: R || Z.label || Z.id,
            hint: Z.hint
          },
          /* @__PURE__ */ f.createElement(
            IM,
            {
              field: Z,
              value: J,
              options: o.options[le],
              disabled: N || z && !a.panel.capabilities.includes("settings.write"),
              onChange: (W) => z ? i({ [Z.id]: W }) : v((oe) => ({
                ...oe,
                [P]: { ...oe[P], [Z.id]: W }
              })),
              onOptionsChange: (W, oe) => {
                z ? i({ [Z.id]: oe }, { [le]: W }) : (i({}, { [le]: W }), v((re) => ({
                  ...re,
                  [P]: { ...re[P], [Z.id]: oe }
                })));
              }
            }
          )
        );
      }
      case "command":
        return /* @__PURE__ */ f.createElement(
          Tt,
          {
            key: A,
            disabled: N || B,
            onClick: () => b(() => s.run(P, m[P]))
          },
          R || a.commands.find((z) => z.id === P)?.name || P
        );
      case "cancel":
        return /* @__PURE__ */ f.createElement(
          Tt,
          {
            key: A,
            disabled: N || !B,
            onClick: () => b(s.cancel)
          },
          R || d("common.cancel")
        );
      case "progress":
        return /* @__PURE__ */ f.createElement(
          xM,
          {
            key: A,
            value: c.progress,
            total: c.total,
            label: c.message || d(`sdk.${c.state}`)
          }
        );
      case "texts":
        return /* @__PURE__ */ f.createElement(VM, { key: A });
      case "results":
        return c.state === "completed" ? Array.isArray(c.result) || c.result?.kind === "paged" ? /* @__PURE__ */ f.createElement(YM, { key: c.id }) : /* @__PURE__ */ f.createElement("pre", { key: A }, JSON.stringify(c.result, null, 2)) : null;
      case "preview":
        return c.state === "completed" ? /* @__PURE__ */ f.createElement(qM, { key: c.id }) : null;
      case "summary":
        return /* @__PURE__ */ f.createElement("p", { key: A }, R || c.message);
    }
  });
  return /* @__PURE__ */ f.createElement("div", { className: "rl-stack" }, x(a.panel.content ?? []), c.error && /* @__PURE__ */ f.createElement(Zl, { message: c.error }), y && /* @__PURE__ */ f.createElement(Zl, { message: y }));
}
function aD(a, o = {}) {
  const i = Xx.createRoot(a);
  return i.render(
    /* @__PURE__ */ Un.createElement(BM, { ...o }, /* @__PURE__ */ Un.createElement(KM, null))
  ), () => i.unmount();
}
function QM({
  rows: a,
  columns: o,
  rowKey: i
}) {
  return /* @__PURE__ */ f.createElement("table", { className: "rl-table" }, /* @__PURE__ */ f.createElement("thead", null, /* @__PURE__ */ f.createElement("tr", null, o.map((c) => /* @__PURE__ */ f.createElement("th", { key: c.id, scope: "col" }, c.label)))), /* @__PURE__ */ f.createElement("tbody", null, a.map((c) => /* @__PURE__ */ f.createElement("tr", { key: i(c) }, o.map((s) => /* @__PURE__ */ f.createElement("td", { key: s.id }, s.render(c)))))));
}
const ZM = /* @__PURE__ */ Object.freeze(/* @__PURE__ */ Object.defineProperty({
  __proto__: null,
  DataTable: QM
}, Symbol.toStringTag, { value: "Module" }));
export {
  aD as mountPanel
};
