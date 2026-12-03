"use client";
import { useCallback, useEffect, useState } from "react";
import { access, errorText, passkey } from "../lib/access-client";

type Ref = { id: string; name: string };
type RequestRow = {
  _id: string;
  account: string;
  name: string;
  kind: string;
  role: string;
  state: string;
  expires: string;
};
type Dashboard = {
  account: string;
  name: string;
  projects: Ref[];
  requests: RequestRow[];
};
type Resource = Ref & { kind: string; production: boolean };
type Grant = {
  role: string;
  service?: string | null;
  environment?: string | null;
};
type Info = {
  project: string;
  name: string;
  manage: boolean;
  audit: boolean;
  resources: Resource[];
  bindings: { service: string; environment: string; enabled: boolean }[];
};
type Members = {
  revision: number;
  members: { account: string; grants: Grant[] }[];
  teamMembers: Record<string, string[]>;
  requests: RequestRow[];
};
type Proposal = {
  _id: string;
  service: string;
  environment: string;
  enabled: boolean;
  state: string;
  canApprove: boolean;
  canApply: boolean;
  proposer: string;
  revision: number;
};
type Event = {
  _id: string;
  action: string;
  actor: string;
  at: string;
  correlation: string;
  detail: Record<string, unknown>;
};
const roles = ["reader", "developer", "approver", "auditor", "administrator"];
const roleOptions = roles.map((v) => <option key={v}>{v}</option>);
const invoke = <T,>(kind: string, params: object = {}) =>
  access<T>("projects", { kind, ...params });
function formData(e: React.FormEvent<HTMLFormElement>) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget).entries()) as Record<
    string,
    string
  >;
}
function ResourceSelect({
  name,
  items,
  optional = false,
}: {
  name: string;
  items: Ref[];
  optional?: boolean;
}) {
  return (
    <label>
      {name}
      <select name={name} required={!optional}>
        <option value="">
          {optional ? "Whole project" : "Select " + name}
        </option>
        {items.map((r) => (
          <option key={r.id} value={r.id}>
            {r.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function ProjectWorkspace() {
  const [dashboard, setDashboard] = useState<Dashboard>(),
    [selected, select] = useState(""),
    [tab, setTab] = useState("Inventory");
  const [info, setInfo] = useState<Info>(),
    [members, setMembers] = useState<Members>(),
    [proposals, setProposals] = useState<Proposal[]>([]);
  const [events, setEvents] = useState<Event[]>([]),
    [before, setBefore] = useState<string | null>(null),
    [filters, setFilters] = useState<Record<string, string>>({});
  const [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false),
    [join, setJoin] = useState(""),
    [link, setLink] = useState("");
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision((v) => v + 1), []);
  useEffect(() => {
    let live = true;
    async function load() {
      setBusy(true);
      setInfo(undefined);
      setMembers(undefined);
      setEvents([]);
      setProposals([]);
      setBefore(null);
      const d = await invoke<Dashboard>("dashboard");
      if (!live) return;
      setDashboard(d);
      setJoin(sessionStorage.getItem("shipsense.join") ?? "");
      const project = selected || d.projects[0]?.id;
      if (!project) return;
      const i = await access<Info>("inventory", { kind: "inventory", project });
      if (!live) return;
      setInfo(i);
      if (tab === "People" && i.manage) {
        const v = await invoke<Members>("members", { project });
        if (live) setMembers(v);
      }
      if (tab === "Approvals") {
        const v = await invoke<{ proposals: Proposal[] }>("proposals", {
          project,
        });
        if (live) setProposals(v.proposals);
      }
      if (tab === "Audit" && i.audit) {
        const v = await invoke<{ events: Event[]; before: string | null }>(
          "audit",
          { project, ...filters },
        );
        if (live) {
          setEvents(v.events);
          setBefore(v.before);
        }
      }
    }
    const timer = window.setTimeout(() => {
      void load()
        .catch((e) => {
          if (live) setMessage(errorText(e));
        })
        .finally(() => {
          if (live) setBusy(false);
        });
    }, 0);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [selected, tab, revision, filters]);
  async function run(f: () => Promise<unknown>, notice = "Saved.") {
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      await f();
      setMessage(notice);
    } catch (e) {
      setMessage(errorText(e));
    } finally {
      setBusy(false);
      reload();
    }
  }
  const project = info?.project;
  const command = (kind: string, data: object = {}) =>
    invoke(kind, { project, ...data });
  const services = info?.resources.filter((r) => r.kind === "service") ?? [],
    environments =
      info?.resources.filter((r) => r.kind === "environment") ?? [],
    teams = info?.resources.filter((r) => r.kind === "team") ?? [];
  const title = (id: string) =>
    info?.resources.find((r) => r.id === id)?.name ?? id;
  const action = (name: string, f: () => Promise<unknown>) => (
    <button type="button" disabled={busy} onClick={() => void run(f)}>
      {name}
    </button>
  );
  const pending = (r: RequestRow) => r.state === "pending";
  return (
    <>
      <p role="status">{message || (busy ? "Loading…" : "")}</p>
      {!dashboard ? (
        <button onClick={reload}>Reload workspace</button>
      ) : (
        <>
          <p>
            Your account reference <code>{dashboard.account}</code>
          </p>
          <form
            onSubmit={(e) => {
              const { name } = formData(e);
              void run(async () => {
                const v = await invoke<{ project: string }>("create", {
                  name,
                  requestId: crypto.randomUUID(),
                });
                select(v.project);
                setTab("Inventory");
              });
            }}
          >
            <label>
              Project name <input name="name" required maxLength={120} />
            </label>
            <button disabled={busy}>Create project</button>
          </form>
          {join && (
            <section>
              <h2>Private invitation link</h2>
              {action("Request to join", async () => {
                await invoke("join", { token: join });
                sessionStorage.removeItem("shipsense.join");
                setJoin("");
              })}
            </section>
          )}
          {dashboard.requests.length > 0 && (
            <section>
              <h2>My invitations and requests</h2>
              <ul>
                {dashboard.requests.map((r) => (
                  <li key={r._id}>
                    {r.name} · {r.kind} · {r.state}{" "}
                    {pending(r) &&
                      (r.kind === "invite" ? (
                        <>
                          {action("Accept", () =>
                            invoke("accept", { request: r._id }),
                          )}
                          {action("Decline", () =>
                            invoke("decline", { request: r._id }),
                          )}
                        </>
                      ) : (
                        action("Withdraw", () =>
                          invoke("withdraw", { request: r._id }),
                        )
                      ))}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {dashboard.projects.length > 0 && (
            <label>
              Open project{" "}
              <select
                value={selected || dashboard.projects[0].id}
                onChange={(e) => {
                  select(e.target.value);
                  setLink("");
                  setTab("Inventory");
                  setFilters({});
                }}
              >
                {dashboard.projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {info && (
            <section className="foundation-state">
              <h2>{info.name}</h2>
              <nav aria-label="Project sections">
                {[
                  "Inventory",
                  ...(info.manage ? ["People"] : []),
                  "Approvals",
                  ...(info.audit ? ["Audit"] : []),
                ].map((t) => (
                  <button
                    key={t}
                    aria-pressed={tab === t}
                    onClick={() => setTab(t)}
                  >
                    {t}
                  </button>
                ))}
              </nav>
              {tab === "Inventory" && (
                <>
                  <h3>Resources</h3>
                  <ul>
                    {info.resources.map((r) => (
                      <li key={r.id}>
                        {r.name} · {r.kind}
                        {r.kind === "environment" &&
                          (r.production
                            ? " · production"
                            : " · non-production")}
                      </li>
                    ))}
                  </ul>
                  {info.manage && (
                    <form
                      onSubmit={(e) => {
                        const f = formData(e);
                        void run(() =>
                          command("addResource", {
                            resource: f.kind,
                            name: f.name,
                            production: f.production === "on",
                            team: f.team || null,
                          }),
                        );
                      }}
                    >
                      <label>
                        Type
                        <select name="kind">
                          {[
                            "team",
                            "service",
                            "environment",
                            "serviceAccount",
                          ].map((k) => (
                            <option key={k}>{k}</option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Name
                        <input name="name" required maxLength={120} />
                      </label>
                      <ResourceSelect name="team" items={teams} optional />
                      <label>
                        <input type="checkbox" name="production" />
                        Production environment
                      </label>
                      <button disabled={busy}>Add resource</button>
                    </form>
                  )}
                  <h3>Service bindings</h3>
                  <ul>
                    {info.bindings.map((b) => (
                      <li key={b.service + b.environment}>
                        {title(b.service)} / {title(b.environment)} ·{" "}
                        {b.enabled ? "Enabled" : "Disabled"}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {tab === "People" && members && (
                <>
                  <h3>Invite a member</h3>
                  <form
                    onSubmit={(e) => {
                      const f = formData(e);
                      void run(() =>
                        command("invite", { account: f.account, role: f.role }),
                      );
                    }}
                  >
                    <label>
                      Account reference
                      <input name="account" required />
                    </label>
                    <label>
                      Role<select name="role">{roleOptions}</select>
                    </label>
                    <button disabled={busy}>Invite</button>
                  </form>
                  {action("Generate new join link", async () => {
                    const v = await invoke<{ token: string }>("rotateLink", {
                      project,
                    });
                    setLink(location.origin + "/join#token=" + v.token);
                  })}
                  {action("Revoke join link", async () => {
                    await command("revokeLink");
                    setLink("");
                  })}
                  {link && (
                    <label>
                      Private join link
                      <input
                        readOnly
                        value={link}
                        onFocus={(e) => e.target.select()}
                      />
                    </label>
                  )}
                  <h3>Pending access</h3>
                  {members.requests.filter(pending).map((r) => (
                    <form
                      key={r._id}
                      onSubmit={(e) => {
                        const f = formData(e);
                        void run(() =>
                          invoke("approveRequest", {
                            request: r._id,
                            role: f.role,
                          }),
                        );
                      }}
                    >
                      {r.kind} · {r.account}{" "}
                      {r.kind === "request" ? (
                        <>
                          <select aria-label="Role on approval" name="role">
                            {roleOptions}
                          </select>
                          <button disabled={busy}>Approve request</button>
                          {action("Decline", () =>
                            invoke("rejectRequest", { request: r._id }),
                          )}
                        </>
                      ) : (
                        action("Withdraw invitation", () =>
                          invoke("revokeInvite", { request: r._id }),
                        )
                      )}
                    </form>
                  ))}
                  <h3>Teams</h3>
                  {teams.map((team) => (
                    <details key={team.id}>
                      <summary>{team.name}</summary>
                      <ul>
                        {(members.teamMembers[team.id] ?? []).map((account) => (
                          <li key={account}>
                            {account}{" "}
                            {action("Remove from team", () =>
                              command("setTeamMember", {
                                team: team.id,
                                account,
                                active: false,
                                revision: members.revision,
                              }),
                            )}
                          </li>
                        ))}
                      </ul>
                      <form
                        onSubmit={(e) => {
                          const f = formData(e);
                          void run(() =>
                            command("setTeamMember", {
                              team: team.id,
                              account: f.account,
                              active: true,
                              revision: members.revision,
                            }),
                          );
                        }}
                      >
                        <label>
                          Project member
                          <select name="account" required>
                            <option value="">Select member</option>
                            {members.members.map((m) => (
                              <option key={m.account} value={m.account}>
                                {m.account}
                              </option>
                            ))}
                          </select>
                        </label>
                        <button disabled={busy}>Add to team</button>
                      </form>
                    </details>
                  ))}
                  <h3>Members and grants</h3>
                  {members.members.map((m) => (
                    <details key={m.account}>
                      <summary>
                        {m.account} · {m.grants.map((g) => g.role).join(", ")}
                      </summary>
                      <ul>
                        {m.grants.map((g, index) => (
                          <li key={index}>
                            {g.role} ·{" "}
                            {[g.service, g.environment]
                              .filter(Boolean)
                              .map((x) => title(x!))
                              .join(" / ") || "Whole project"}{" "}
                            {action("Remove grant", () =>
                              command("setGrants", {
                                revision: members.revision,
                                account: m.account,
                                grants: m.grants.filter((_, i) => i !== index),
                              }),
                            )}
                          </li>
                        ))}
                      </ul>
                      <form
                        onSubmit={(e) => {
                          const f = formData(e);
                          void run(() =>
                            command("setGrants", {
                              revision: members.revision,
                              account: m.account,
                              grants: [
                                ...m.grants,
                                {
                                  role: f.role,
                                  service: f.service || null,
                                  environment: f.environment || null,
                                },
                              ],
                            }),
                          );
                        }}
                      >
                        <label>
                          Additional role
                          <select name="role">{roleOptions}</select>
                        </label>
                        <ResourceSelect
                          name="service"
                          items={services}
                          optional
                        />
                        <ResourceSelect
                          name="environment"
                          items={environments}
                          optional
                        />
                        <button disabled={busy}>Grant role</button>
                      </form>
                      {action("Remove member", () =>
                        command("setGrants", {
                          revision: members.revision,
                          account: m.account,
                          grants: [],
                        }),
                      )}
                    </details>
                  ))}
                </>
              )}
              {tab === "Approvals" && (
                <>
                  <h3>Propose a binding change</h3>
                  <form
                    onSubmit={(e) => {
                      const f = formData(e);
                      void run(() =>
                        command("propose", {
                          service: f.service,
                          environment: f.environment,
                          enabled: f.effect === "enable",
                        }),
                      );
                    }}
                  >
                    <ResourceSelect name="service" items={services} />
                    <ResourceSelect
                      name="environment"
                      items={environments.filter((r) => !r.production)}
                    />
                    <label>
                      Change
                      <select name="effect">
                        <option>enable</option>
                        <option>disable</option>
                      </select>
                    </label>
                    <button disabled={busy}>Submit proposal</button>
                  </form>
                  <h3>Proposals</h3>
                  {proposals.map((p) => (
                    <article key={p._id}>
                      <p>
                        {p.enabled ? "Enable" : "Disable"} {title(p.service)} in{" "}
                        {title(p.environment)} · {p.state}
                      </p>
                      <p>
                        Proposed by {p.proposer} against binding revision{" "}
                        {p.revision}
                      </p>
                      {p.canApprove && p.state === "pending" && (
                        <>
                          {action("Approve with passkey", () =>
                            passkey({
                              kind: "approveStart",
                              project,
                              proposal: p._id,
                            }),
                          )}
                          {action("Decline proposal", () =>
                            command("declineProposal", { proposal: p._id }),
                          )}
                        </>
                      )}
                      {p.canApply &&
                        p.state === "approved" &&
                        action("Apply change", () =>
                          command("apply", { proposal: p._id }),
                        )}
                      {info.audit && (
                        <button
                          onClick={() => {
                            setFilters({ correlation: p._id });
                            setTab("Audit");
                          }}
                        >
                          View related history
                        </button>
                      )}
                    </article>
                  ))}
                </>
              )}
              {tab === "Audit" && (
                <>
                  <h3>Audit history</h3>
                  <form
                    onSubmit={(e) => {
                      const f = formData(e);
                      setFilters(
                        Object.fromEntries(
                          Object.entries(f)
                            .filter(([, v]) => v)
                            .map(([k, v]) => [
                              k,
                              k === "since" || k === "until"
                                ? new Date(v).toISOString()
                                : v,
                            ]),
                        ),
                      );
                    }}
                  >
                    <label>
                      Correlation ID
                      <input
                        name="correlation"
                        defaultValue={filters.correlation}
                      />
                    </label>
                    <label>
                      From
                      <input name="since" type="datetime-local" />
                    </label>
                    <label>
                      Until
                      <input name="until" type="datetime-local" />
                    </label>
                    <ResourceSelect name="service" items={services} optional />
                    <ResourceSelect
                      name="environment"
                      items={environments}
                      optional
                    />
                    <button>Filter history</button>
                  </form>
                  <ol>
                    {events.map((e) => (
                      <li key={e._id}>
                        {new Date(e.at).toLocaleString()} · {e.action} ·{" "}
                        {e.actor}{" "}
                        <small>
                          {Object.entries(e.detail)
                            .map(
                              ([k, v]) =>
                                k +
                                " " +
                                (typeof v === "object"
                                  ? JSON.stringify(v)
                                  : String(v)),
                            )
                            .join(", ")}
                        </small>
                      </li>
                    ))}
                  </ol>
                  {before && (
                    <button
                      onClick={async () => {
                        try {
                          const v = await invoke<{
                            events: Event[];
                            before: string | null;
                          }>("audit", { project, ...filters, before });
                          setEvents([...events, ...v.events]);
                          setBefore(v.before);
                        } catch (e) {
                          setMessage(errorText(e));
                        }
                      }}
                    >
                      Older events
                    </button>
                  )}
                </>
              )}
            </section>
          )}
        </>
      )}
    </>
  );
}
