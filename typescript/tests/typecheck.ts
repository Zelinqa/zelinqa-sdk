import { fileURLToPath } from "node:url";
import ts from "typescript";

/**
 * Type-checks a documented code snippet with the SDK's compiler options, resolving
 * `@zelinqa/sdk` to the sources. Returns the diagnostics; an empty list means the
 * snippet compiles against the public exports.
 */
export function typecheckSnippet(code: string, name = "snippet.ts"): string[] {
  const configPath = fileURLToPath(new URL("../tsconfig.json", import.meta.url));
  const config = ts.readConfigFile(configPath, ts.sys.readFile);
  if (config.error !== undefined) {
    return [ts.flattenDiagnosticMessageText(config.error.messageText, "\n")];
  }
  const parsed = ts.parseJsonConfigFileContent(
    config.config,
    ts.sys,
    fileURLToPath(new URL("../", import.meta.url)),
  );
  const path = fileURLToPath(new URL(`./${name}`, import.meta.url));
  const options = {
    ...parsed.options,
    paths: { "@zelinqa/sdk": [fileURLToPath(new URL("../src/index.ts", import.meta.url))] },
  };
  const host = ts.createCompilerHost(options);
  const originalSource = host.getSourceFile.bind(host);
  host.getSourceFile = (file, languageVersion, onError, shouldCreateNewSourceFile) =>
    file === path
      ? ts.createSourceFile(file, code, languageVersion, true)
      : originalSource(file, languageVersion, onError, shouldCreateNewSourceFile);
  const program = ts.createProgram([path], options, host);
  return ts
    .getPreEmitDiagnostics(program)
    .map((diagnostic) => ts.flattenDiagnosticMessageText(diagnostic.messageText, "\n"));
}
