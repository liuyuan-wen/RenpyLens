/** Reversible contributions shared by bundled and external modules. */
export class ContributionRegistry<T extends { id: string }> {
  private owners = new Map<string, T[]>();
  private snapshot: T[] = [];
  private listeners = new Set<() => void>();
  values = () => this.snapshot;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  register(owner: string, contributions: T[]) {
    const other = new Set([...this.owners].filter(([key]) => key !== owner).flatMap(([, rows]) => rows.map((row) => row.id)));
    const ids = contributions.map((row) => row.id);
    if (new Set(ids).size !== ids.length || ids.some((id) => other.has(id))) throw new Error("Duplicate UI contribution");
    this.owners.set(owner, contributions);
    this.changed();
    return () => {
      if (this.owners.get(owner) !== contributions) return;
      this.owners.delete(owner); this.changed();
    };
  }
  private changed() {
    this.snapshot = [...this.owners.values()].flat();
    for (const listener of this.listeners) listener();
  }
}
