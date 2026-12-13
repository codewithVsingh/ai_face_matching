import type { Folder } from '../api/types'

export type FolderNode = Folder & { children: FolderNode[] }

/** Folders arrive as a flat list (adjacency list); build the nested tree, siblings sorted by name. */
export function buildTree(folders: Folder[]): FolderNode[] {
  const byId = new Map<string, FolderNode>(folders.map((f) => [f.id, { ...f, children: [] }]))
  const roots: FolderNode[] = []
  for (const node of byId.values()) {
    const parent = node.parent_id ? byId.get(node.parent_id) : undefined
    ;(parent ? parent.children : roots).push(node)
  }
  const sort = (xs: FolderNode[]) => {
    xs.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base', numeric: true }))
    xs.forEach((x) => sort(x.children))
  }
  sort(roots)
  return roots
}

/** Depth-first list with the nesting level, for indented <option>s. */
export function flattenTree(nodes: FolderNode[], depth = 0): { folder: Folder; depth: number }[] {
  return nodes.flatMap((n) => [{ folder: n, depth }, ...flattenTree(n.children, depth + 1)])
}
