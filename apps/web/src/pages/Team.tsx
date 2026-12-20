import { useCallback, useEffect, useState } from "react";
import { api, type Invitation, type Member } from "../services/api";
import { Field, Form } from "./Form";
import { Icon } from "./Icon";

const ROLES = ["owner", "admin", "manager", "agent", "viewer"];

export function Team({ canManage }: { canManage: boolean }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    setMembers(await api.members());
    if (canManage) setInvitations(await api.invitations());
  }, [canManage]);

  const run = useCallback(
    async (action: () => Promise<unknown>) => {
      setProblem("");
      try {
        await action();
      } catch (error) {
        setProblem((error as Error).message);
      }
      // Reload either way, so a refused change does not stay on screen.
      await load().catch((error: Error) => setProblem(error.message));
    },
    [load],
  );

  useEffect(() => {
    load().catch((error: Error) => setProblem(error.message));
  }, [load]);

  return (
    <section>
      <h2>Team</h2>
      {problem && <p role="alert">{problem}</p>}
      <ul>
        {members.map((member) => (
          <li key={member.id}>
            <span>{member.full_name}</span> <span>{member.email}</span>{" "}
            {canManage ? (
              <>
                <select
                  aria-label={`Role of ${member.email}`}
                  value={member.role}
                  onChange={(event) => run(() => api.changeRole(member.id, event.target.value))}
                >
                  {ROLES.map((role) => (
                    <option key={role} value={role}>
                      {role.charAt(0).toUpperCase() + role.slice(1)}
                    </option>
                  ))}
                </select>
                <button type="button" className="danger" onClick={() => run(() => api.removeMember(member.id))}>
                  <Icon name="trash" />
                  Remove
                </button>
              </>
            ) : (
              <em>{member.role}</em>
            )}
          </li>
        ))}
      </ul>
      {canManage && (
        <>
          <Form
            submit="Send invitation"
            icon="send"
            resetOnDone
            action={async (values) => {
              setMessage("");
              await api.invite(values.email, values.role);
              setMessage(`Invitation sent to ${values.email}.`);
              await load();
            }}
          >
            <Field label="Invite by email" name="email" type="email" icon="mail" />
            <label>
              Role
              <select name="role" defaultValue="agent">
                {ROLES.map((role) => (
                  <option key={role} value={role}>
                    {role.charAt(0).toUpperCase() + role.slice(1)}
                  </option>
                ))}
              </select>
            </label>
          </Form>
          {message && <p role="status">{message}</p>}
          <ul>
            {invitations.map((invitation) => (
              <li key={invitation.id}>
                <span>
                  Invited: {invitation.email} ({invitation.role})
                </span>{" "}
                <button type="button" onClick={() => run(() => api.revokeInvitation(invitation.id))}>
                  Cancel invitation
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
