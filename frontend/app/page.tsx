"use client";
import { useState, useEffect } from "react";
import {
  Wallet,
  ShieldPlus,
  ChartColumn,
  LayoutDashboard,
  Files,
  FileUp,
  LogOut,
  ShieldCheck,
  Menu,
  X,
  ArrowRight,
} from "lucide-react";
import { api, User, message, labels } from "../lib/api";
import { Brand, Loading, ErrorBox } from "../components/common";
import Queue from "../components/Queue";
import Upload from "../components/Upload";
import Workspace from "../components/Workspace";

import { Reports } from "../components/Finance";
const nav = [
  ["overview", "Overview", LayoutDashboard],
  ["invoices", "Invoices", Files],
  ["upload", "Upload PDF", FileUp],
  ["payments", "Payments", Wallet],
  ["reimbursements", "Reimbursements", ShieldPlus],
  ["reports", "Reconciliation", ChartColumn],
] as const;
export default function Home() {
  const [user, setUser] = useState<User | null | undefined>(undefined),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [route, setRoute] = useState("overview"),
    [menu, setMenu] = useState(false);
  useEffect(() => {
    const change = () => {
      setRoute(location.hash.slice(1) || "overview");
      setMenu(false);
      window.scrollTo(0, 0);
    };
    const session = () =>
      api
        .session()
        .then((s) => {
          setUser(s.user);
          if (!s.user)
            setError("Session expired or access changed. Sign in again.");
        })
        .catch((e) => setError(message(e)));
    change();
    api
      .session()
      .then((s) => setUser(s.user))
      .catch((e) => {
        setUser(null);
        setError(message(e));
      });
    window.addEventListener("hashchange", change);
    window.addEventListener("session-check", session);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("session-check", session);
    };
  }, []);
  async function auth(form?: FormData) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (form) {
        await api.session();
        setUser(
          (
            await api.login(
              String(form.get("username")),
              String(form.get("password"))
            )
          ).user
        );
      } else {
        await api.logout();
        location.hash = "overview";
        setUser(null);
      }
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  if (user === undefined) return <Loading />;
  if (!user)
    return (
      <main className="login">
        <form
          aria-labelledby="sign-in-title"
          className="panel stack"
          onSubmit={(e) => {
            e.preventDefault();
            void auth(new FormData(e.currentTarget));
          }}
        >
          <Brand />
          <div>
            <h1 id="sign-in-title">Sign in</h1>
            <p>Access your invoice review workspace.</p>
          </div>
          <ErrorBox error={error} />
          <label>
            Username
            <input autoComplete="username" name="username" required />
          </label>
          <label>
            Password
            <input
              autoComplete="current-password"
              name="password"
              type="password"
              required
            />
          </label>
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
            <ArrowRight size={16} />
          </button>
          <p className="text-center text-xs">
            Demo workspace · Synthetic data only
          </p>
        </form>
      </main>
    );
  const [section, arg] = route.split("/");
  const detail = section === "invoice" && /^\d+$/.test(arg);
  const current = detail ? "invoices" : section;
  return (
    <div className="shell">
      {menu && (
        <button
          className="shade"
          aria-label="Close menu"
          onClick={() => setMenu(false)}
        />
      )}
      <aside className={menu ? "open" : ""}>
        <Brand />
        <nav>
          <h3>Workspace</h3>
          {nav.map(([key, name, Icon]) => (
            <a
              key={key}
              href={"#" + key}
              onClick={() => setMenu(false)}
              aria-current={current === key ? "page" : undefined}
            >
              <Icon size={19} />
              {name}
            </a>
          ))}
        </nav>
        <div className="demo">
          <ShieldCheck size={19} />
          <div>
            <b>Demo workspace</b>
            <p>Synthetic data only</p>
          </div>
        </div>
      </aside>
      <div className="main">
        <header>
          <button
            className="mobile"
            aria-label="Toggle menu"
            onClick={() => setMenu(!menu)}
          >
            {menu ? <X /> : <Menu />}
          </button>
          <span className="crumb">
            Workspace　/　
            <b>
              {detail
                ? "Invoice review"
                : nav.find((n) => n[0] === section)?.[1] || "Overview"}
            </b>
          </span>
          <span className="avatar">
            {user.username.slice(0, 2).toUpperCase()}
          </span>
          <div className="identity">
            <b>{user.username}</b>
            <p>{user.role}</p>
          </div>
          <button
            aria-label="Log out"
            title="Log out"
            onClick={() => auth()}
            disabled={busy}
          >
            <LogOut size={17} />
          </button>
        </header>
        <main className="content">
          <ErrorBox error={error} />
          {detail ? (
            <Workspace key={arg} id={Number(arg)} user={user} />
          ) : ["payments", "reimbursements", "reports"].includes(section) ? (
            <Reports key={section} section={section} />
          ) : section === "upload" ? (
            <Upload />
          ) : (
            <Queue
              key={route}
              overview={section !== "invoices"}
              initial={Object.hasOwn(labels, arg) ? arg : ""}
            />
          )}
        </main>
      </div>
    </div>
  );
}
