// node_modules/@mdi/js/mdi.js
var e = "M12 12L8 16H11V22H13V16H16M19 3H18V1H16V3H8V1H6V3H5C3.9 3 3 3.9 3 5V19C3 20.11 3.9 21 5 21H9V19H5V8H19V19H15V21H19C20.11 21 21 20.11 21 19V5C21 3.9 20.11 3 19 3Z", t = globalThis, n = t.ShadowRoot && (t.ShadyCSS === void 0 || t.ShadyCSS.nativeShadow) && "adoptedStyleSheets" in Document.prototype && "replace" in CSSStyleSheet.prototype, r = Symbol(), i = /* @__PURE__ */ new WeakMap(), a = class {
	constructor(e, t, n) {
		if (this._$cssResult$ = !0, n !== r) throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");
		this.cssText = e, this.t = t;
	}
	get styleSheet() {
		let e = this.o, t = this.t;
		if (n && e === void 0) {
			let n = t !== void 0 && t.length === 1;
			n && (e = i.get(t)), e === void 0 && ((this.o = e = new CSSStyleSheet()).replaceSync(this.cssText), n && i.set(t, e));
		}
		return e;
	}
	toString() {
		return this.cssText;
	}
}, o = (e) => new a(typeof e == "string" ? e : e + "", void 0, r), s = (e, ...t) => new a(e.length === 1 ? e[0] : t.reduce((t, n, r) => t + ((e) => {
	if (!0 === e._$cssResult$) return e.cssText;
	if (typeof e == "number") return e;
	throw Error("Value passed to 'css' function must be a 'css' function result: " + e + ". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.");
})(n) + e[r + 1], e[0]), e, r), c = (e, r) => {
	if (n) e.adoptedStyleSheets = r.map((e) => e instanceof CSSStyleSheet ? e : e.styleSheet);
	else for (let n of r) {
		let r = document.createElement("style"), i = t.litNonce;
		i !== void 0 && r.setAttribute("nonce", i), r.textContent = n.cssText, e.appendChild(r);
	}
}, l = n ? (e) => e : (e) => e instanceof CSSStyleSheet ? ((e) => {
	let t = "";
	for (let n of e.cssRules) t += n.cssText;
	return o(t);
})(e) : e, { is: u, defineProperty: d, getOwnPropertyDescriptor: ee, getOwnPropertyNames: te, getOwnPropertySymbols: ne, getPrototypeOf: re } = Object, f = globalThis, ie = f.trustedTypes, ae = ie ? ie.emptyScript : "", oe = f.reactiveElementPolyfillSupport, p = (e, t) => e, m = {
	toAttribute(e, t) {
		switch (t) {
			case Boolean:
				e = e ? ae : null;
				break;
			case Object:
			case Array: e = e == null ? e : JSON.stringify(e);
		}
		return e;
	},
	fromAttribute(e, t) {
		let n = e;
		switch (t) {
			case Boolean:
				n = e !== null;
				break;
			case Number:
				n = e === null ? null : Number(e);
				break;
			case Object:
			case Array: try {
				n = JSON.parse(e);
			} catch {
				n = null;
			}
		}
		return n;
	}
}, h = (e, t) => !u(e, t), se = {
	attribute: !0,
	type: String,
	converter: m,
	reflect: !1,
	useDefault: !1,
	hasChanged: h
};
Symbol.metadata ??= Symbol("metadata"), f.litPropertyMetadata ??= /* @__PURE__ */ new WeakMap();
var g = class extends HTMLElement {
	static addInitializer(e) {
		this._$Ei(), (this.l ??= []).push(e);
	}
	static get observedAttributes() {
		return this.finalize(), this._$Eh && [...this._$Eh.keys()];
	}
	static createProperty(e, t = se) {
		if (t.state && (t.attribute = !1), this._$Ei(), this.prototype.hasOwnProperty(e) && ((t = Object.create(t)).wrapped = !0), this.elementProperties.set(e, t), !t.noAccessor) {
			let n = Symbol(), r = this.getPropertyDescriptor(e, n, t);
			r !== void 0 && d(this.prototype, e, r);
		}
	}
	static getPropertyDescriptor(e, t, n) {
		let { get: r, set: i } = ee(this.prototype, e) ?? {
			get() {
				return this[t];
			},
			set(e) {
				this[t] = e;
			}
		};
		return {
			get: r,
			set(t) {
				let a = r?.call(this);
				i?.call(this, t), this.requestUpdate(e, a, n);
			},
			configurable: !0,
			enumerable: !0
		};
	}
	static getPropertyOptions(e) {
		return this.elementProperties.get(e) ?? se;
	}
	static _$Ei() {
		if (this.hasOwnProperty(p("elementProperties"))) return;
		let e = re(this);
		e.finalize(), e.l !== void 0 && (this.l = [...e.l]), this.elementProperties = new Map(e.elementProperties);
	}
	static finalize() {
		if (this.hasOwnProperty(p("finalized"))) return;
		if (this.finalized = !0, this._$Ei(), this.hasOwnProperty(p("properties"))) {
			let e = this.properties, t = [...te(e), ...ne(e)];
			for (let n of t) this.createProperty(n, e[n]);
		}
		let e = this[Symbol.metadata];
		if (e !== null) {
			let t = litPropertyMetadata.get(e);
			if (t !== void 0) for (let [e, n] of t) this.elementProperties.set(e, n);
		}
		this._$Eh = /* @__PURE__ */ new Map();
		for (let [e, t] of this.elementProperties) {
			let n = this._$Eu(e, t);
			n !== void 0 && this._$Eh.set(n, e);
		}
		this.elementStyles = this.finalizeStyles(this.styles);
	}
	static finalizeStyles(e) {
		let t = [];
		if (Array.isArray(e)) {
			let n = new Set(e.flat(1 / 0).reverse());
			for (let e of n) t.unshift(l(e));
		} else e !== void 0 && t.push(l(e));
		return t;
	}
	static _$Eu(e, t) {
		let n = t.attribute;
		return !1 === n ? void 0 : typeof n == "string" ? n : typeof e == "string" ? e.toLowerCase() : void 0;
	}
	constructor() {
		super(), this._$Ep = void 0, this.isUpdatePending = !1, this.hasUpdated = !1, this._$Em = null, this._$Ev();
	}
	_$Ev() {
		this._$ES = new Promise((e) => this.enableUpdating = e), this._$AL = /* @__PURE__ */ new Map(), this._$E_(), this.requestUpdate(), this.constructor.l?.forEach((e) => e(this));
	}
	addController(e) {
		(this._$EO ??= /* @__PURE__ */ new Set()).add(e), this.renderRoot !== void 0 && this.isConnected && e.hostConnected?.();
	}
	removeController(e) {
		this._$EO?.delete(e);
	}
	_$E_() {
		let e = /* @__PURE__ */ new Map(), t = this.constructor.elementProperties;
		for (let n of t.keys()) this.hasOwnProperty(n) && (e.set(n, this[n]), delete this[n]);
		e.size > 0 && (this._$Ep = e);
	}
	createRenderRoot() {
		let e = this.shadowRoot ?? this.attachShadow(this.constructor.shadowRootOptions);
		return c(e, this.constructor.elementStyles), e;
	}
	connectedCallback() {
		this.renderRoot ??= this.createRenderRoot(), this.enableUpdating(!0), this._$EO?.forEach((e) => e.hostConnected?.());
	}
	enableUpdating(e) {}
	disconnectedCallback() {
		this._$EO?.forEach((e) => e.hostDisconnected?.());
	}
	attributeChangedCallback(e, t, n) {
		this._$AK(e, n);
	}
	_$ET(e, t) {
		let n = this.constructor.elementProperties.get(e), r = this.constructor._$Eu(e, n);
		if (r !== void 0 && !0 === n.reflect) {
			let i = (n.converter?.toAttribute === void 0 ? m : n.converter).toAttribute(t, n.type);
			this._$Em = e, i == null ? this.removeAttribute(r) : this.setAttribute(r, i), this._$Em = null;
		}
	}
	_$AK(e, t) {
		let n = this.constructor, r = n._$Eh.get(e);
		if (r !== void 0 && this._$Em !== r) {
			let e = n.getPropertyOptions(r), i = typeof e.converter == "function" ? { fromAttribute: e.converter } : e.converter?.fromAttribute === void 0 ? m : e.converter;
			this._$Em = r;
			let a = i.fromAttribute(t, e.type);
			this[r] = a ?? this._$Ej?.get(r) ?? a, this._$Em = null;
		}
	}
	requestUpdate(e, t, n, r = !1, i) {
		if (e !== void 0) {
			let a = this.constructor;
			if (!1 === r && (i = this[e]), n ??= a.getPropertyOptions(e), !((n.hasChanged ?? h)(i, t) || n.useDefault && n.reflect && i === this._$Ej?.get(e) && !this.hasAttribute(a._$Eu(e, n)))) return;
			this.C(e, t, n);
		}
		!1 === this.isUpdatePending && (this._$ES = this._$EP());
	}
	C(e, t, { useDefault: n, reflect: r, wrapped: i }, a) {
		n && !(this._$Ej ??= /* @__PURE__ */ new Map()).has(e) && (this._$Ej.set(e, a ?? t ?? this[e]), !0 !== i || a !== void 0) || (this._$AL.has(e) || (this.hasUpdated || n || (t = void 0), this._$AL.set(e, t)), !0 === r && this._$Em !== e && (this._$Eq ??= /* @__PURE__ */ new Set()).add(e));
	}
	async _$EP() {
		this.isUpdatePending = !0;
		try {
			await this._$ES;
		} catch (e) {
			Promise.reject(e);
		}
		let e = this.scheduleUpdate();
		return e != null && await e, !this.isUpdatePending;
	}
	scheduleUpdate() {
		return this.performUpdate();
	}
	performUpdate() {
		if (!this.isUpdatePending) return;
		if (!this.hasUpdated) {
			if (this.renderRoot ??= this.createRenderRoot(), this._$Ep) {
				for (let [e, t] of this._$Ep) this[e] = t;
				this._$Ep = void 0;
			}
			let e = this.constructor.elementProperties;
			if (e.size > 0) for (let [t, n] of e) {
				let { wrapped: e } = n, r = this[t];
				!0 !== e || this._$AL.has(t) || r === void 0 || this.C(t, void 0, n, r);
			}
		}
		let e = !1, t = this._$AL;
		try {
			(e = this.shouldUpdate(t)) ? (this.willUpdate(t), this._$EO?.forEach((e) => e.hostUpdate?.()), this.update(t)) : this._$EM();
		} catch (t) {
			throw e = !1, this._$EM(), t;
		}
		e && this._$AE(t);
	}
	willUpdate(e) {}
	_$AE(e) {
		this._$EO?.forEach((e) => e.hostUpdated?.()), this.hasUpdated || (this.hasUpdated = !0, this.firstUpdated(e)), this.updated(e);
	}
	_$EM() {
		this._$AL = /* @__PURE__ */ new Map(), this.isUpdatePending = !1;
	}
	get updateComplete() {
		return this.getUpdateComplete();
	}
	getUpdateComplete() {
		return this._$ES;
	}
	shouldUpdate(e) {
		return !0;
	}
	update(e) {
		this._$Eq &&= this._$Eq.forEach((e) => this._$ET(e, this[e])), this._$EM();
	}
	updated(e) {}
	firstUpdated(e) {}
};
g.elementStyles = [], g.shadowRootOptions = { mode: "open" }, g[p("elementProperties")] = /* @__PURE__ */ new Map(), g[p("finalized")] = /* @__PURE__ */ new Map(), oe?.({ ReactiveElement: g }), (f.reactiveElementVersions ??= []).push("2.1.2");
// node_modules/lit-html/lit-html.js
var _ = globalThis, ce = (e) => e, v = _.trustedTypes, le = v ? v.createPolicy("lit-html", { createHTML: (e) => e }) : void 0, ue = "$lit$", y = `lit$${Math.random().toFixed(9).slice(2)}$`, de = "?" + y, et = `<${de}>`, b = document, x = () => b.createComment(""), S = (e) => e === null || typeof e != "object" && typeof e != "function", C = Array.isArray, tt = (e) => C(e) || typeof e?.[Symbol.iterator] == "function", w = "[ 	\n\f\r]", T = /<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g, nt = /-->/g, rt = />/g, E = RegExp(`>|${w}(?:([^\\s"'>=/]+)(${w}*=${w}*(?:[^ 	
\r"'\`<>=]|("|')|))|$)`, "g"), D = /'/g, O = /"/g, k = /^(?:script|style|textarea|title)$/i, A = ((e) => (t, ...n) => ({
	_$litType$: e,
	strings: t,
	values: n
}))(1), j = Symbol.for("lit-noChange"), M = Symbol.for("lit-nothing"), it = /* @__PURE__ */ new WeakMap(), N = b.createTreeWalker(b, 129);
function at(e, t) {
	if (!C(e) || !e.hasOwnProperty("raw")) throw Error("invalid template strings array");
	return le === void 0 ? t : le.createHTML(t);
}
var ot = (e, t) => {
	let n = e.length - 1, r = [], i, a = t === 2 ? "<svg>" : t === 3 ? "<math>" : "", o = T;
	for (let t = 0; t < n; t++) {
		let n = e[t], s, c, l = -1, u = 0;
		for (; u < n.length && (o.lastIndex = u, (c = o.exec(n)) !== null);) u = o.lastIndex, o === T ? c[1] === "!--" ? o = nt : c[1] === void 0 ? c[2] === void 0 ? c[3] !== void 0 && (o = E) : (k.test(c[2]) && (i = RegExp("</" + c[2], "g")), o = E) : o = rt : o === E ? c[0] === ">" ? (o = i ?? T, l = -1) : c[1] === void 0 ? l = -2 : (l = o.lastIndex - c[2].length, s = c[1], o = c[3] === void 0 ? E : c[3] === "\"" ? O : D) : o === O || o === D ? o = E : o === nt || o === rt ? o = T : (o = E, i = void 0);
		let d = o === E && e[t + 1].startsWith("/>") ? " " : "";
		a += o === T ? n + et : l >= 0 ? (r.push(s), n.slice(0, l) + ue + n.slice(l) + y + d) : n + y + (l === -2 ? t : d);
	}
	return [at(e, a + (e[n] || "<?>") + (t === 2 ? "</svg>" : t === 3 ? "</math>" : "")), r];
}, P = class e {
	constructor({ strings: t, _$litType$: n }, r) {
		let i;
		this.parts = [];
		let a = 0, o = 0, s = t.length - 1, c = this.parts, [l, u] = ot(t, n);
		if (this.el = e.createElement(l, r), N.currentNode = this.el.content, n === 2 || n === 3) {
			let e = this.el.content.firstChild;
			e.replaceWith(...e.childNodes);
		}
		for (; (i = N.nextNode()) !== null && c.length < s;) {
			if (i.nodeType === 1) {
				if (i.hasAttributes()) for (let e of i.getAttributeNames()) if (e.endsWith(ue)) {
					let t = u[o++], n = i.getAttribute(e).split(y), r = /([.?@])?(.*)/.exec(t);
					c.push({
						type: 1,
						index: a,
						name: r[2],
						strings: n,
						ctor: r[1] === "." ? ct : r[1] === "?" ? lt : r[1] === "@" ? ut : L
					}), i.removeAttribute(e);
				} else e.startsWith(y) && (c.push({
					type: 6,
					index: a
				}), i.removeAttribute(e));
				if (k.test(i.tagName)) {
					let e = i.textContent.split(y), t = e.length - 1;
					if (t > 0) {
						i.textContent = v ? v.emptyScript : "";
						for (let n = 0; n < t; n++) i.append(e[n], x()), N.nextNode(), c.push({
							type: 2,
							index: ++a
						});
						i.append(e[t], x());
					}
				}
			} else if (i.nodeType === 8) {
				if (i.data === de) c.push({
					type: 2,
					index: a
				});
				else {
					let e = -1;
					for (; (e = i.data.indexOf(y, e + 1)) !== -1;) c.push({
						type: 7,
						index: a
					}), e += y.length - 1;
				}
			}
			a++;
		}
	}
	static createElement(e, t) {
		let n = b.createElement("template");
		return n.innerHTML = e, n;
	}
};
function F(e, t, n = e, r) {
	if (t === j) return t;
	let i = r === void 0 ? n._$Cl : n._$Co?.[r], a = S(t) ? void 0 : t._$litDirective$;
	return i?.constructor !== a && (i?._$AO?.(!1), a === void 0 ? i = void 0 : (i = new a(e))._$AT(e, n, r), r === void 0 ? n._$Cl = i : (n._$Co ??= [])[r] = i), i !== void 0 && (t = F(e, i._$AS(e, t.values), i, r)), t;
}
var st = class {
	constructor(e, t) {
		this._$AV = [], this._$AN = void 0, this._$AD = e, this._$AM = t;
	}
	get parentNode() {
		return this._$AM.parentNode;
	}
	get _$AU() {
		return this._$AM._$AU;
	}
	u(e) {
		let { el: { content: t }, parts: n } = this._$AD, r = (e?.creationScope ?? b).importNode(t, !0);
		N.currentNode = r;
		let i = N.nextNode(), a = 0, o = 0, s = n[0];
		for (; s !== void 0;) {
			if (a === s.index) {
				let t;
				s.type === 2 ? t = new I(i, i.nextSibling, this, e) : s.type === 1 ? t = new s.ctor(i, s.name, s.strings, this, e) : s.type === 6 && (t = new dt(i, this, e)), this._$AV.push(t), s = n[++o];
			}
			a !== s?.index && (i = N.nextNode(), a++);
		}
		return N.currentNode = b, r;
	}
	p(e) {
		let t = 0;
		for (let n of this._$AV) n !== void 0 && (n.strings === void 0 ? n._$AI(e[t]) : (n._$AI(e, n, t), t += n.strings.length - 2)), t++;
	}
}, I = class e {
	get _$AU() {
		return this._$AM?._$AU ?? this._$Cv;
	}
	constructor(e, t, n, r) {
		this.type = 2, this._$AH = M, this._$AN = void 0, this._$AA = e, this._$AB = t, this._$AM = n, this.options = r, this._$Cv = r?.isConnected ?? !0;
	}
	get parentNode() {
		let e = this._$AA.parentNode, t = this._$AM;
		return t !== void 0 && e?.nodeType === 11 && (e = t.parentNode), e;
	}
	get startNode() {
		return this._$AA;
	}
	get endNode() {
		return this._$AB;
	}
	_$AI(e, t = this) {
		e = F(this, e, t), S(e) ? e === M || e == null || e === "" ? (this._$AH !== M && this._$AR(), this._$AH = M) : e !== this._$AH && e !== j && this._(e) : e._$litType$ === void 0 ? e.nodeType === void 0 ? tt(e) ? this.k(e) : this._(e) : this.T(e) : this.$(e);
	}
	O(e) {
		return this._$AA.parentNode.insertBefore(e, this._$AB);
	}
	T(e) {
		this._$AH !== e && (this._$AR(), this._$AH = this.O(e));
	}
	_(e) {
		this._$AH !== M && S(this._$AH) ? this._$AA.nextSibling.data = e : this.T(b.createTextNode(e)), this._$AH = e;
	}
	$(e) {
		let { values: t, _$litType$: n } = e, r = typeof n == "number" ? this._$AC(e) : (n.el === void 0 && (n.el = P.createElement(at(n.h, n.h[0]), this.options)), n);
		if (this._$AH?._$AD === r) this._$AH.p(t);
		else {
			let e = new st(r, this), n = e.u(this.options);
			e.p(t), this.T(n), this._$AH = e;
		}
	}
	_$AC(e) {
		let t = it.get(e.strings);
		return t === void 0 && it.set(e.strings, t = new P(e)), t;
	}
	k(t) {
		C(this._$AH) || (this._$AH = [], this._$AR());
		let n = this._$AH, r, i = 0;
		for (let a of t) i === n.length ? n.push(r = new e(this.O(x()), this.O(x()), this, this.options)) : r = n[i], r._$AI(a), i++;
		i < n.length && (this._$AR(r && r._$AB.nextSibling, i), n.length = i);
	}
	_$AR(e = this._$AA.nextSibling, t) {
		for (this._$AP?.(!1, !0, t); e !== this._$AB;) {
			let t = ce(e).nextSibling;
			ce(e).remove(), e = t;
		}
	}
	setConnected(e) {
		this._$AM === void 0 && (this._$Cv = e, this._$AP?.(e));
	}
}, L = class {
	get tagName() {
		return this.element.tagName;
	}
	get _$AU() {
		return this._$AM._$AU;
	}
	constructor(e, t, n, r, i) {
		this.type = 1, this._$AH = M, this._$AN = void 0, this.element = e, this.name = t, this._$AM = r, this.options = i, n.length > 2 || n[0] !== "" || n[1] !== "" ? (this._$AH = Array(n.length - 1).fill(/* @__PURE__ */ new String()), this.strings = n) : this._$AH = M;
	}
	_$AI(e, t = this, n, r) {
		let i = this.strings, a = !1;
		if (i === void 0) e = F(this, e, t, 0), (a = !S(e) || e !== this._$AH && e !== j) && (this._$AH = e);
		else {
			let r = e, o, s;
			for (e = i[0], o = 0; o < i.length - 1; o++) (s = F(this, r[n + o], t, o)) === j && (s = this._$AH[o]), a ||= !S(s) || s !== this._$AH[o], s === M ? e = M : e !== M && (e += (s ?? "") + i[o + 1]), this._$AH[o] = s;
		}
		a && !r && this.j(e);
	}
	j(e) {
		e === M ? this.element.removeAttribute(this.name) : this.element.setAttribute(this.name, e ?? "");
	}
}, ct = class extends L {
	constructor() {
		super(...arguments), this.type = 3;
	}
	j(e) {
		this.element[this.name] = e === M ? void 0 : e;
	}
}, lt = class extends L {
	constructor() {
		super(...arguments), this.type = 4;
	}
	j(e) {
		this.element.toggleAttribute(this.name, !!e && e !== M);
	}
}, ut = class extends L {
	constructor(e, t, n, r, i) {
		super(e, t, n, r, i), this.type = 5;
	}
	_$AI(e, t = this) {
		if ((e = F(this, e, t, 0) ?? M) === j) return;
		let n = this._$AH, r = e === M && n !== M || e.capture !== n.capture || e.once !== n.once || e.passive !== n.passive, i = e !== M && (n === M || r);
		r && this.element.removeEventListener(this.name, this, n), i && this.element.addEventListener(this.name, this, e), this._$AH = e;
	}
	handleEvent(e) {
		typeof this._$AH == "function" ? this._$AH.call(this.options?.host ?? this.element, e) : this._$AH.handleEvent(e);
	}
}, dt = class {
	constructor(e, t, n) {
		this.element = e, this.type = 6, this._$AN = void 0, this._$AM = t, this.options = n;
	}
	get _$AU() {
		return this._$AM._$AU;
	}
	_$AI(e) {
		F(this, e);
	}
};
(0, _.litHtmlPolyfillSupport)?.(P, I), (_.litHtmlVersions ??= []).push("3.3.3");
var en = (e, t, n) => {
	let r = n?.renderBefore ?? t, i = r._$litPart$;
	if (i === void 0) {
		let e = n?.renderBefore ?? null;
		r._$litPart$ = i = new I(t.insertBefore(x(), e), e, void 0, n ?? {});
	}
	return i._$AI(e), i;
}, R = globalThis, z = class extends g {
	constructor() {
		super(...arguments), this.renderOptions = { host: this }, this._$Do = void 0;
	}
	createRenderRoot() {
		let e = super.createRenderRoot();
		return this.renderOptions.renderBefore ??= e.firstChild, e;
	}
	update(e) {
		let t = this.render();
		this.hasUpdated || (this.renderOptions.isConnected = this.isConnected), super.update(e), this._$Do = en(t, this.renderRoot, this.renderOptions);
	}
	connectedCallback() {
		super.connectedCallback(), this._$Do?.setConnected(!0);
	}
	disconnectedCallback() {
		super.disconnectedCallback(), this._$Do?.setConnected(!1);
	}
	render() {
		return j;
	}
};
z._$litElement$ = !0, z.finalized = !0, R.litElementHydrateSupport?.({ LitElement: z }), (0, R.litElementPolyfillSupport)?.({ LitElement: z }), (R.litElementVersions ??= []).push("4.2.2");
// src/strings.ts
var B = {
	cardName: "Calendar ICS Importer",
	cardDescription: "Import .ics files into a Local Calendar.",
	defaultTitle: "Import calendar file",
	dropHint: "Drop an .ics file here",
	or: "or",
	chooseFile: "Choose .ics file",
	chooseAnother: "Choose another file",
	notIcs: "“{name}” isn’t an .ics calendar file.",
	calendarLabel: "Calendar",
	calendarPlaceholder: "Choose a calendar…",
	chooseCalendarFirst: "Choose a calendar to import into.",
	noCalendars: "No Local Calendars found. Add a calendar with the Local Calendar integration first.",
	fixedCalendarMissing: "Calendar “{entity}” isn’t a Local Calendar or doesn’t exist.",
	checking: "Checking {name}…",
	importing: "Importing {name}…",
	undoing: "Undoing import…",
	previewHeading: "Preview",
	previewNothing: "There’s nothing new to import from this file.",
	ignored: {
		one: "{n} event ignored",
		other: "{n} events ignored"
	},
	importButton: "Import",
	cancelButton: "Cancel",
	allDay: "All day",
	repeats: "Repeats",
	untitled: "(No title)",
	badges: {
		add: "New",
		update: "Update",
		skip: "Skip",
		cancel: "Cancel"
	},
	summary: {
		added: "{n} added",
		updated: "{n} updated",
		cancelled: "{n} cancelled",
		skipped: "{n} skipped (already on calendar)",
		nothing: "Nothing to import"
	},
	separator: ", ",
	extrasSeparator: " · ",
	warnings: {
		one: "{n} warning",
		other: "{n} warnings"
	},
	errors: {
		one: "{n} error",
		other: "{n} errors"
	},
	importedInto: "Imported into {calendar}",
	undo: "Undo",
	undone: "Import undone",
	done: "Done",
	errorPrefix: "Import failed: {reason}",
	undoFailed: "Couldn’t undo: {reason}",
	uploadFailed: "Upload failed ({status})",
	uploadTooLarge: "The file is too large to upload.",
	unknownError: "Something went wrong.",
	editor: {
		title: "Title",
		calendar: "Calendar choice",
		calendarPick: "Let the user pick each time",
		calendarFixed: "Always use one calendar",
		entityPick: "Preselected calendar",
		entityFixed: "Calendar",
		entityHelperPick: "Optional. Selected when the card opens.",
		entityHelperFixed: "Every import goes into this calendar.",
		onExisting: "When an event is already on the calendar",
		onExistingUpdate: "Update it if the file’s version is newer",
		onExistingSkip: "Keep the calendar’s version",
		onExistingReplace: "Always replace it with the file’s version",
		preview: "Show a preview before importing"
	},
	config: {
		invalidCalendar: "calendar must be “pick” or “fixed”",
		invalidOnExisting: "on_existing must be “update_if_newer”, “skip” or “replace”",
		invalidPreview: "preview must be true or false",
		fixedNeedsEntity: "entity is required when calendar is “fixed”"
	}
};
function V(e, t = {}) {
	return e.replace(/\{(\w+)\}/g, (e, n) => n in t ? String(t[n]) : e);
}
var H = /* @__PURE__ */ new Map();
function U(e, t, n = "en") {
	let r = H.get(n);
	return r || (r = new Intl.PluralRules(n), H.set(n, r)), V(e[r.select(t)] ?? e.other, { n: t });
}
// src/api.ts
var W = "ics_importer";
async function tn(e, t) {
	let n = new FormData();
	n.append("file", t, t.name);
	let r = await e.fetchWithAuth("/api/file_upload", {
		method: "POST",
		body: n
	});
	if (r.status === 413) throw Error(B.uploadTooLarge);
	if (!r.ok) throw Error(V(B.uploadFailed, { status: r.status }));
	let i = await r.json();
	if (!i?.file_id) throw Error(B.unknownError);
	return i.file_id;
}
async function nn(e, t, n, r, i) {
	let a = await tn(e, t), o = await e.callService(W, "import_ics", {
		file_id: a,
		on_existing: r,
		dry_run: i
	}, { entity_id: n }, !1, !0);
	if (!o?.response) throw Error(B.unknownError);
	return an(o.response);
}
async function rn(e, t) {
	await e.callService(W, "undo_last_import", {}, { entity_id: t }, !1);
}
function an(e) {
	return {
		calendar: e.calendar ?? "",
		dry_run: !!e.dry_run,
		added: e.added ?? 0,
		updated: e.updated ?? 0,
		cancelled: e.cancelled ?? 0,
		skipped: e.skipped ?? 0,
		ignored: e.ignored ?? 0,
		events: e.events ?? [],
		warnings: e.warnings ?? [],
		errors: e.errors ?? [],
		import_id: e.import_id ?? null
	};
}
// src/calendars.ts
function G(e, t) {
	return t.startsWith("calendar.") && e.entities?.[t]?.platform === "local_calendar";
}
function K(e) {
	return Object.keys(e.entities ?? {}).filter((t) => G(e, t)).map((t) => ({
		entity_id: t,
		name: q(e, t)
	})).sort((e, t) => e.name.localeCompare(t.name));
}
function q(e, t) {
	let n = e.states?.[t]?.attributes?.friendly_name;
	return typeof n == "string" && n ? n : e.entities?.[t]?.name || t;
}
// src/config.ts
var J = "ics-importer-card", on = "ics-importer-card-editor", sn = ["pick", "fixed"], cn = [
	"update_if_newer",
	"skip",
	"replace"
], Y = {
	calendar: "pick",
	on_existing: "update_if_newer",
	preview: !0
};
function ln(e) {
	if (!e || typeof e != "object") throw Error("Invalid configuration");
	let t = {
		...Y,
		...e
	};
	if (!sn.includes(t.calendar)) throw Error(B.config.invalidCalendar);
	if (!cn.includes(t.on_existing)) throw Error(B.config.invalidOnExisting);
	if (typeof t.preview != "boolean") throw Error(B.config.invalidPreview);
	if (t.calendar === "fixed" && !t.entity) throw Error(B.config.fixedNeedsEntity);
	return t;
}
var un = {
	integration: "local_calendar",
	domain: "calendar"
};
function dn(e) {
	let t = e === "fixed";
	return [
		{
			name: "title",
			selector: { text: {} }
		},
		{
			name: "calendar",
			required: !0,
			selector: { select: {
				mode: "dropdown",
				options: [{
					value: "pick",
					label: B.editor.calendarPick
				}, {
					value: "fixed",
					label: B.editor.calendarFixed
				}]
			} }
		},
		{
			name: "entity",
			required: t,
			selector: { entity: { filter: un } }
		},
		{
			name: "on_existing",
			required: !0,
			selector: { select: {
				mode: "dropdown",
				options: [
					{
						value: "update_if_newer",
						label: B.editor.onExistingUpdate
					},
					{
						value: "skip",
						label: B.editor.onExistingSkip
					},
					{
						value: "replace",
						label: B.editor.onExistingReplace
					}
				]
			} }
		},
		{
			name: "preview",
			selector: { boolean: {} }
		}
	];
}
function er(e, t) {
	switch (e) {
		case "title": return B.editor.title;
		case "calendar": return B.editor.calendar;
		case "entity": return t === "fixed" ? B.editor.entityFixed : B.editor.entityPick;
		case "on_existing": return B.editor.onExisting;
		case "preview": return B.editor.preview;
		default: return e;
	}
}
function tr(e, t) {
	if (e === "entity") return t === "fixed" ? B.editor.entityHelperFixed : B.editor.entityHelperPick;
}
function nr(e) {
	return {
		...Y,
		...e
	};
}
function rr(e, t) {
	let n = { type: e };
	for (let [e, r] of Object.entries(t)) e !== "type" && r != null && r !== "" && (n[e] = r);
	return n;
}
// src/format.ts
var ir = [
	"added",
	"updated",
	"cancelled",
	"skipped"
];
function X(e) {
	let t = function(e) {
		let t = ir.filter((t) => (e[t] ?? 0) > 0).map((t) => V(B.summary[t], { n: e[t] }));
		return t.length ? t.join(B.separator) : B.summary.nothing;
	}(e), n = e.warnings?.length ?? 0, r = e.errors?.length ?? 0;
	return n && (t += B.extrasSeparator + U(B.warnings, n)), r && (t += B.extrasSeparator + U(B.errors, r)), t;
}
function ar() {
	try {
		let e = Intl.DateTimeFormat().resolvedOptions().timeZone;
		return e && /^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(e) ? e : void 0;
	} catch {}
}
function or(e, t, n = ar() ?? null) {
	return e.time_zone === "local" && n ? n : t;
}
function sr(e) {
	if (e.time_format === "12") return !0;
	if (e.time_format === "24") return !1;
	let t = e.time_format === "language" ? e.language : void 0;
	try {
		return !!new Intl.DateTimeFormat(t, { hour: "numeric" }).resolvedOptions().hour12;
	} catch {
		return !!new Intl.DateTimeFormat(void 0, { hour: "numeric" }).resolvedOptions().hour12;
	}
}
function cr(e) {
	let t = e.locale ?? {
		language: e.language,
		time_format: "language",
		time_zone: "server"
	};
	return {
		language: t.language || e.language || "en",
		timeZone: or(t, e.config.time_zone),
		hour12: sr(t)
	};
}
var lr = /^(\d{4})-(\d{2})-(\d{2})$/;
function ur(e) {
	let t = lr.exec(e.slice(0, 10));
	if (t) return new Date(Date.UTC(Number(t[1]), Number(t[2]) - 1, Number(t[3])));
}
function dr(e, t) {
	try {
		return new Intl.DateTimeFormat(e, t);
	} catch {
		return new Intl.DateTimeFormat(void 0, t);
	}
}
function ei(e, t, n) {
	return typeof e.formatRange == "function" ? e.formatRange(t, n) : `${e.format(t)} – ${e.format(n)}`;
}
var ti = {
	weekday: "short",
	month: "short",
	day: "numeric",
	year: "numeric"
};
function ni(e, t) {
	if (e.all_day) {
		let n = ur(e.start);
		if (!n) return e.start;
		let r = e.end ? ur(e.end) : void 0, i = r ? /* @__PURE__ */ new Date(r.getTime() - 864e5) : n, a = dr(t.language, {
			...ti,
			timeZone: "UTC"
		});
		return i.getTime() <= n.getTime() ? a.format(n) : ei(a, n, i);
	}
	let n = new Date(e.start);
	if (Number.isNaN(n.getTime())) return e.start;
	let r = dr(t.language, {
		...ti,
		hour: "numeric",
		minute: "2-digit",
		hour12: t.hour12,
		timeZone: t.timeZone
	}), i = e.end ? new Date(e.end) : void 0;
	return !i || Number.isNaN(i.getTime()) || i.getTime() <= n.getTime() ? r.format(n) : ei(r, n, i);
}
function Z(e) {
	if (typeof e == "string" && e) return e;
	if (e && typeof e == "object" && "message" in e) {
		let t = e.message;
		if (typeof t == "string" && t) return t;
	}
	return B.unknownError;
}
// src/styles.ts
var ri = s`
  :host {
    display: block;
    --ics-radius: var(--ha-border-radius-md, 8px);
    --ics-gap: 12px;
  }
  ha-card {
    height: 100%;
    overflow: hidden;
  }
  .content {
    display: flex;
    flex-direction: column;
    gap: var(--ics-gap);
    padding: 16px;
  }
  .content.with-header {
    padding-top: 0;
  }
  .icon,
  .tiny-icon,
  .big-icon,
  .chevron {
    fill: currentColor;
    flex: none;
  }
  .icon {
    width: 20px;
    height: 20px;
  }
  .tiny-icon {
    width: 14px;
    height: 14px;
  }
  .big-icon {
    width: 40px;
    height: 40px;
    color: var(--primary-color);
  }

  /* Calendar picker */
  .select-field {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .field-label {
    font-size: 0.85em;
    color: var(--secondary-text-color);
  }
  .select-wrap {
    position: relative;
    display: block;
  }
  select {
    width: 100%;
    box-sizing: border-box;
    appearance: none;
    -webkit-appearance: none;
    font: inherit;
    color: var(--primary-text-color);
    background: var(--input-fill-color, var(--secondary-background-color));
    border: 1px solid var(--divider-color);
    border-radius: var(--ics-radius);
    padding: 10px 40px 10px 12px;
    min-height: 44px;
    cursor: pointer;
  }
  select:focus-visible {
    outline: 2px solid var(--primary-color);
    outline-offset: 1px;
  }
  select:disabled {
    opacity: 0.6;
    cursor: default;
  }
  select option {
    color: var(--primary-text-color);
    background: var(--card-background-color);
  }
  .chevron {
    position: absolute;
    right: 10px;
    top: 50%;
    width: 22px;
    height: 22px;
    transform: translateY(-50%);
    pointer-events: none;
    color: var(--secondary-text-color);
  }
  .fixed-calendar {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--secondary-text-color);
  }

  /* Drop zone */
  .dropzone {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    text-align: center;
    padding: 20px 12px;
    border: 2px dashed var(--divider-color);
    border-radius: var(--ics-radius);
    transition:
      border-color 0.15s,
      background-color 0.15s;
  }
  .dropzone.over {
    border-color: var(--primary-color);
    background: color-mix(in srgb, var(--primary-color) 8%, transparent);
  }
  .dropzone.disabled {
    opacity: 0.6;
  }
  .hint {
    color: var(--secondary-text-color);
  }
  .hint.small {
    font-size: 0.85em;
  }
  .file-name {
    font-weight: 500;
    word-break: break-all;
  }

  /* Buttons */
  button {
    font: inherit;
    font-weight: 500;
    border-radius: var(--ics-radius);
    padding: 8px 16px;
    min-height: 40px;
    cursor: pointer;
    border: none;
  }
  button:focus-visible {
    outline: 2px solid var(--primary-color);
    outline-offset: 2px;
  }
  button:disabled {
    opacity: 0.5;
    cursor: default;
  }
  button.primary {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  button.text {
    background: transparent;
    color: var(--primary-color);
  }
  button.text:hover:not(:disabled) {
    background: color-mix(in srgb, var(--primary-color) 10%, transparent);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px;
  }

  /* Busy */
  .busy {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 16px 4px;
    color: var(--secondary-text-color);
    word-break: break-word;
  }
  .spinner {
    flex: none;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 3px solid color-mix(in srgb, var(--primary-color) 25%, transparent);
    border-top-color: var(--primary-color);
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spinner {
      animation-duration: 2.4s;
    }
  }

  /* Preview and result */
  .preview,
  .result {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .preview-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 8px;
  }
  .section-title {
    font-weight: 500;
  }
  .preview-head .file-name {
    font-weight: normal;
    color: var(--secondary-text-color);
    font-size: 0.9em;
  }
  .summary {
    font-weight: 500;
  }
  .muted {
    color: var(--secondary-text-color);
    font-size: 0.9em;
  }
  .events {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 320px;
    overflow-y: auto;
    border: 1px solid var(--divider-color);
    border-radius: var(--ics-radius);
  }
  .event {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 8px 12px;
  }
  .event + .event {
    border-top: 1px solid var(--divider-color);
  }
  .event-main {
    flex: 1;
    min-width: 0;
  }
  .event-title {
    overflow-wrap: anywhere;
  }
  .event-time,
  .event-reason {
    font-size: 0.85em;
    color: var(--secondary-text-color);
  }
  .event-reason {
    font-style: italic;
  }
  .repeat {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    margin-left: 6px;
    white-space: nowrap;
  }
  .badge {
    flex: none;
    font-size: 0.75em;
    font-weight: 500;
    line-height: 1;
    padding: 4px 8px;
    border-radius: 999px;
    --badge-color: var(--secondary-text-color);
    color: var(--badge-color);
    background: color-mix(in srgb, var(--badge-color) 15%, transparent);
    white-space: nowrap;
  }
  .badge.add {
    --badge-color: var(--success-color, #43a047);
  }
  .badge.update {
    --badge-color: var(--info-color, #039be5);
  }
  .badge.cancel {
    --badge-color: var(--error-color, #db4437);
  }

  /* Alerts and messages */
  .alert {
    padding: 8px 12px;
    border-radius: var(--ics-radius);
    border-left: 4px solid var(--alert-color);
    background: color-mix(in srgb, var(--alert-color) 12%, transparent);
    color: var(--primary-text-color);
    overflow-wrap: anywhere;
  }
  .alert.error {
    --alert-color: var(--error-color, #db4437);
  }
  .alert.warning {
    --alert-color: var(--warning-color, #ffa600);
  }
  .messages {
    border-radius: var(--ics-radius);
    padding: 6px 12px;
    background: color-mix(in srgb, var(--msg-color) 10%, transparent);
  }
  .messages.warning {
    --msg-color: var(--warning-color, #ffa600);
  }
  .messages.error {
    --msg-color: var(--error-color, #db4437);
  }
  .messages summary {
    cursor: pointer;
    font-weight: 500;
  }
  .messages ul {
    margin: 6px 0 2px;
    padding-left: 20px;
    font-size: 0.9em;
    overflow-wrap: anywhere;
  }

  @media (max-width: 450px) {
    .content {
      padding: 12px;
    }
    .content.with-header {
      padding-top: 0;
    }
    .actions button {
      flex: 1;
    }
  }
`, Q = 1e4;
function ii(e) {
	return /\.(ics|ical|ifb|icalendar)$/i.test(e.name) || e.type === "text/calendar";
}
function $(e, t = "icon") {
	return A`<svg class=${t} viewBox="0 0 24 24" aria-hidden="true"><path d=${e}></path></svg>`;
}
var ai = class extends z {
	static {
		this.properties = {
			hass: { attribute: !1 },
			_config: { state: !0 },
			_phase: { state: !0 },
			_file: { state: !0 },
			_selected: { state: !0 },
			_busyText: { state: !0 },
			_preview: { state: !0 },
			_result: { state: !0 },
			_resultEntity: { state: !0 },
			_error: { state: !0 },
			_dragOver: { state: !0 }
		};
	}
	static {
		this.styles = ri;
	}
	constructor() {
		super(), this.pending = Promise.resolve(), this._phase = "idle", this._dragOver = !1;
	}
	static async getConfigElement() {
		return document.createElement(on);
	}
	static getStubConfig(e) {
		let t = e ? K(e)[0] : void 0;
		return t ? {
			calendar: Y.calendar,
			entity: t.entity_id
		} : { calendar: Y.calendar };
	}
	setConfig(e) {
		let t = ln(e), n = t.calendar !== this._config?.calendar || t.entity !== this._config?.entity;
		this._config = t, n && (this._selected = t.calendar === "pick" ? t.entity : void 0);
	}
	getCardSize() {
		return 3;
	}
	getGridOptions() {
		return {
			columns: 12,
			min_columns: 6,
			rows: "auto"
		};
	}
	get targetEntity() {
		if (!this._config || !this.hass) return;
		if (this._config.calendar === "fixed") {
			let e = this._config.entity;
			return e && G(this.hass, e) ? e : void 0;
		}
		let e = this._selected;
		if (e && G(this.hass, e)) return e;
		let t = K(this.hass);
		return t.length === 1 ? t[0].entity_id : void 0;
	}
	willUpdate(e) {
		e.has("hass") && this.hass && this._selected && !G(this.hass, this._selected) && (this._selected = void 0);
	}
	_toast(e) {
		this.dispatchEvent(new CustomEvent("hass-notification", {
			detail: e,
			bubbles: !0,
			composed: !0
		}));
	}
	_run(e) {
		return this.pending = e(), this.pending;
	}
	selectFile(e) {
		return !e || this._phase === "busy" ? this.pending : (this._result = void 0, this._preview = void 0, ii(e) ? (this._error = void 0, this._file = e, this._start()) : (this._file = void 0, this._error = V(B.notIcs, { name: e.name }), this.pending));
	}
	_start() {
		return !this._file || !this._config ? this.pending : this.targetEntity ? this._config.preview ? this._runPreview() : this._runImport() : (this._phase = "idle", this.pending);
	}
	_runPreview() {
		let e = this._file, t = this.targetEntity;
		if (!e || !t || !this.hass || !this._config) return this.pending;
		let { hass: n } = this, r = this._config.on_existing;
		return this._run(async () => {
			this._phase = "busy", this._busyText = V(B.checking, { name: e.name }), this._preview = void 0;
			try {
				this._preview = await nn(n, e, t, r, !0), this._phase = "preview";
			} catch (e) {
				this._fail(e);
			}
		});
	}
	importNow() {
		return this._runImport();
	}
	_runImport() {
		let e = this._file, t = this.targetEntity;
		if (!e || !t || !this.hass || !this._config) return this.pending;
		let { hass: n } = this, r = this._config.on_existing;
		return this._run(async () => {
			this._phase = "busy", this._busyText = V(B.importing, { name: e.name });
			try {
				let i = await nn(n, e, t, r, !1);
				this._result = i, this._resultEntity = t, this._preview = void 0, this._file = void 0, this._phase = "result";
				let a = i.added + i.updated + i.cancelled > 0;
				this._toast({
					message: X(i),
					duration: Q,
					dismissable: !0,
					action: a ? {
						text: B.undo,
						action: () => void this.undo(t)
					} : void 0
				});
			} catch (e) {
				this._fail(e);
			}
		});
	}
	undo(e = this._resultEntity) {
		if (this._phase === "busy" || !e || !this.hass) return this.pending;
		let { hass: t } = this;
		return this._run(async () => {
			this._phase = "busy", this._busyText = B.undoing;
			try {
				await rn(t, e), this._resultEntity === e && (this._result = void 0, this._resultEntity = void 0), this._phase = this._result ? "result" : this._preview ? "preview" : "idle", this._toast({
					message: B.undone,
					duration: 4e3
				});
			} catch (e) {
				let t = Z(e);
				this._phase = this._result ? "result" : this._preview ? "preview" : "idle", this._error = V(B.undoFailed, { reason: t }), this._toast({
					message: this._error,
					duration: Q,
					dismissable: !0
				});
			}
		});
	}
	_fail(e) {
		let t = Z(e);
		this._error = V(B.errorPrefix, { reason: t }), this._phase = "idle", this._toast({
			message: this._error,
			duration: Q,
			dismissable: !0
		});
	}
	_reset() {
		this._file = void 0, this._preview = void 0, this._result = void 0, this._resultEntity = void 0, this._error = void 0, this._phase = "idle";
	}
	_openPicker() {
		this.renderRoot.querySelector("input[type=file]")?.click();
	}
	_fileChosen(e) {
		let t = e.target, n = t.files?.[0];
		t.value = "", this.selectFile(n);
	}
	_calendarChanged(e) {
		this._selected = e.target.value || void 0, this._error = void 0, this._file && this._phase !== "busy" && this._start();
	}
	_dragEnter(e) {
		e.dataTransfer?.types.includes("Files") && (e.preventDefault(), this._dragOver = !0);
	}
	_dragLeave(e) {
		e.currentTarget.contains(e.relatedTarget) || (this._dragOver = !1);
	}
	_drop(e) {
		e.preventDefault(), this._dragOver = !1, this.selectFile(e.dataTransfer?.files?.[0]);
	}
	render() {
		if (!this._config || !this.hass) return M;
		let e = this._config.title ?? B.defaultTitle;
		return A`
      <ha-card .header=${e || void 0}>
        <div class="content ${e ? "with-header" : ""}">
          ${this._renderCalendar()} ${this._renderBody()}
          ${this._error ? A`<div class="alert error" role="alert">${this._error}</div>` : M}
        </div>
      </ha-card>
    `;
	}
	_renderCalendar() {
		let t = this.hass, n = this._config;
		if (n.calendar === "fixed") {
			let r = n.entity;
			return G(t, r) ? A`<div class="fixed-calendar">${$(e)}<span>${q(t, r)}</span></div>` : A`<div class="alert warning">${V(B.fixedCalendarMissing, { entity: r })}</div>`;
		}
		let r = K(t);
		if (!r.length) return A`<div class="alert warning">${B.noCalendars}</div>`;
		let i = this.targetEntity;
		return A`
      <label class="select-field">
        <span class="field-label">${B.calendarLabel}</span>
        <span class="select-wrap">
          <select @change=${this._calendarChanged} ?disabled=${this._phase === "busy"}>
            ${i ? M : A`<option value="" selected disabled>${B.calendarPlaceholder}</option>`}
            ${r.map((e) => A`<option value=${e.entity_id} ?selected=${e.entity_id === i}>${e.name}</option>`)}
          </select>
          ${$("M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z", "chevron")}
        </span>
      </label>
    `;
	}
	_renderBody() {
		switch (this._phase) {
			case "busy": return A`<div class="busy" role="status"><span class="spinner"></span>${this._busyText}</div>`;
			case "preview": return this._renderPreview();
			case "result": return this._renderResult();
			default: return this._renderDropZone();
		}
	}
	_renderDropZone() {
		let t = this._config, n = this.hass, r = t.calendar === "fixed" && !G(n, t.entity), i = t.calendar === "pick" && !K(n).length, a = r || i, o = !!this._file && !this.targetEntity && !a;
		return A`
      <div
        class="dropzone ${this._dragOver ? "over" : ""} ${a ? "disabled" : ""}"
        @dragenter=${this._dragEnter}
        @dragover=${this._dragEnter}
        @dragleave=${this._dragLeave}
        @drop=${this._drop}
      >
        ${$(e, "big-icon")}
        ${o ? A`<div class="file-name">${this._file.name}</div>
              <div class="hint">${B.chooseCalendarFirst}</div>` : A`<div class="hint">${B.dropHint}</div>
              <div class="hint small">${B.or}</div>`}
        <button class="primary" @click=${this._openPicker} ?disabled=${a}>
          ${o ? B.chooseAnother : B.chooseFile}
        </button>
        <input type="file" accept=".ics,text/calendar" hidden @change=${this._fileChosen} />
      </div>
    `;
	}
	_renderPreview() {
		let e = this._preview, t = cr(this.hass), n = e.added + e.updated + e.cancelled > 0;
		return A`
      <div class="preview">
        <div class="preview-head">
          <span class="section-title">${B.previewHeading}</span>
          <span class="file-name">${this._file?.name}</span>
        </div>
        <div class="summary">${X(e)}</div>
        ${e.ignored ? A`<div class="muted">${U(B.ignored, e.ignored)}</div>` : M}
        ${e.events.length ? A`<ul class="events">
              ${e.events.map((e) => this._renderEvent(e, t))}
            </ul>` : M}
        ${n ? M : A`<div class="muted">${B.previewNothing}</div>`}
        ${this._renderMessages(e, !0)}
        <div class="actions">
          <button class="text" @click=${this._reset}>${B.cancelButton}</button>
          <button class="primary" @click=${() => this.importNow()} ?disabled=${!n}>
            ${B.importButton}
          </button>
        </div>
      </div>
    `;
	}
	_renderEvent(e, t) {
		return A`
      <li class="event">
        <div class="event-main">
          <div class="event-title">${e.summary || B.untitled}</div>
          <div class="event-time">
            ${ni(e, t)}
            ${e.recurring ? A`<span class="repeat" title=${B.repeats}>${$("M17,17H7V14L3,18L7,22V19H19V13H17M7,7H17V10L21,6L17,2V5H5V11H7V7Z", "tiny-icon")}${B.repeats}</span>` : M}
          </div>
          ${e.reason ? A`<div class="event-reason">${e.reason}</div>` : M}
        </div>
        <span class="badge ${e.action}">${B.badges[e.action] ?? e.action}</span>
      </li>
    `;
	}
	_renderMessages(e, t) {
		return A`
      ${e.errors.length ? A`<details class="messages error" ?open=${t}>
            <summary>${U(B.errors, e.errors.length)}</summary>
            <ul>${e.errors.map((e) => A`<li>${e}</li>`)}</ul>
          </details>` : M}
      ${e.warnings.length ? A`<details class="messages warning" ?open=${t && e.warnings.length <= 3}>
            <summary>${U(B.warnings, e.warnings.length)}</summary>
            <ul>${e.warnings.map((e) => A`<li>${e}</li>`)}</ul>
          </details>` : M}
    `;
	}
	_renderResult() {
		let e = this._result, t = e.added + e.updated + e.cancelled > 0, n = this._resultEntity ? q(this.hass, this._resultEntity) : "";
		return A`
      <div class="result">
        <div class="summary">${X(e)}</div>
        ${n ? A`<div class="muted">${V(B.importedInto, { calendar: n })}</div>` : M}
        ${this._renderMessages(e, !1)}
        <div class="actions">
          ${t ? A`<button class="text" @click=${() => this.undo()}>${B.undo}</button>` : M}
          <button class="primary" @click=${this._reset}>${B.done}</button>
        </div>
      </div>
    `;
	}
};
// src/editor.ts
async function oi() {
	if (!customElements.get("ha-form")) try {
		await ((await window.loadCardHelpers?.())?.createCardElement({
			type: "entities",
			entities: []
		})?.constructor)?.getConfigElement?.();
	} catch {}
}
var si = class extends z {
	static {
		this.properties = {
			hass: { attribute: !1 },
			_config: { state: !0 }
		};
	}
	static {
		this.styles = s`
    :host {
      display: block;
    }
  `;
	}
	connectedCallback() {
		super.connectedCallback(), customElements.get("ha-form") || oi().then(() => this.requestUpdate());
	}
	setConfig(e) {
		this._config = e;
	}
	render() {
		if (!this.hass || !this._config) return M;
		let e = this._config.calendar;
		return A`
      <ha-form
        .hass=${this.hass}
        .data=${nr(this._config)}
        .schema=${dn(e)}
        .computeLabel=${(t) => er(t.name, e)}
        .computeHelper=${(t) => tr(t.name, e)}
        @value-changed=${this._valueChanged}
      ></ha-form>
    `;
	}
	_valueChanged(e) {
		e.stopPropagation();
		let t = rr(this._config?.type ?? "custom:ics-importer-card", e.detail.value);
		this._config = t, this.dispatchEvent(new CustomEvent("config-changed", {
			detail: { config: t },
			bubbles: !0,
			composed: !0
		}));
	}
}, ci = "https://github.com/skylord123/ha-calendar-ics-importer";
customElements.get("ics-importer-card") || customElements.define(J, ai), customElements.get("ics-importer-card-editor") || customElements.define(on, si);
function li(e, t) {
	return G(e, t) ? { config: {
		type: `custom:${J}`,
		calendar: "fixed",
		entity: t
	} } : null;
}
window.customCards = window.customCards || [], window.customCards.some((e) => e.type === "ics-importer-card") || window.customCards.push({
	type: J,
	name: B.cardName,
	description: B.cardDescription,
	preview: !0,
	documentationURL: ci,
	getEntitySuggestion: li
});
export { ci as DOCUMENTATION_URL, ai as IcsImporterCard, si as IcsImporterCardEditor, li as getEntitySuggestion };
