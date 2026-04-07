import React from "react";

export type SlotName =
  | "agent.detail.sidebar"
  | "trace.timeline.annotation"
  | "graph.node.overlay"
  | "dashboard.tab";

type SlotComponent = React.ComponentType<Record<string, unknown>>;

const registry = new Map<SlotName, SlotComponent[]>();

export function registerPlugin(slot: SlotName, component: SlotComponent): void {
  const existing = registry.get(slot) ?? [];
  registry.set(slot, [...existing, component]);
}

export function getPlugins(slot: SlotName): SlotComponent[] {
  return registry.get(slot) ?? [];
}

export function SlotRenderer({
  slot,
  props = {},
}: {
  slot: SlotName;
  props?: Record<string, unknown>;
}): React.ReactElement {
  const components = getPlugins(slot);
  return React.createElement(
    React.Fragment,
    null,
    ...components.map((C, i) => React.createElement(C, { key: i, ...props }))
  );
}
