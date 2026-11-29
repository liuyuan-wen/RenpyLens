const tierLabels: Record<string, string> = {
  free: "membership.free",
  basic: "membership.standard",
  plus: "membership.plus",
  pro: "membership.pro",
};

export function membershipTierName(tier: string, translate: (key: string) => string) {
  const label = tierLabels[tier.toLowerCase()];
  return label ? translate(label) : tier.replace(/^./, letter => letter.toUpperCase());
}
