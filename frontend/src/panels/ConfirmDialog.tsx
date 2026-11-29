import { useFriday } from "../store/useFriday";
import { send } from "../ws/client";

/** Safety gate UI: sensitive tool calls wait here until the user approves or declines. */
export function ConfirmDialog() {
  const confirm = useFriday((s) => s.confirm);
  if (!confirm) return null;
  const trust = confirm.tool === "trust_path";
  const session = confirm.tool === "dev_session";
  const answer = (approved: boolean) => {
    send({ type: "confirm.response", id: confirm.id, approved });
    useFriday.setState({ confirm: null });
  };
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
      <div role="alertdialog" className="w-full max-w-sm rounded-lg border border-warn bg-surface p-5 space-y-4">
        <h2 className="text-xs tracking-[0.3em] text-warn">
          {trust ? "TRUST THIS FOLDER?" : session ? "START A CODING SESSION?" : "CONFIRMATION REQUIRED"}
        </h2>
        <p className="text-sm">{trust ? "Friday needs access to work on your request:" : "Friday wants to:"}</p>
        <p className="font-mono text-sm text-accent break-words">{confirm.summary}</p>
        {trust && (
          <p className="text-xs text-dim leading-relaxed">
            The folder is added to this environment, so she won't ask again here. Moving or deleting
            files still needs your OK each time. You can remove access in the Environment panel.
          </p>
        )}
        <div className="flex gap-3 justify-end">
          <button onClick={() => answer(false)} className="px-4 py-2 rounded-lg border border-line text-sm">{trust ? "DON'T TRUST" : "DECLINE"}</button>
          <button onClick={() => answer(true)} autoFocus className="px-4 py-1.5 rounded-lg border border-warn text-warn text-xs tracking-widest">{trust ? "TRUST" : session ? "ALLOW 60 MIN" : "APPROVE"}</button>
        </div>
      </div>
    </div>
  );
}
