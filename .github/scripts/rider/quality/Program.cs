using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

var files = JsonSerializer.Deserialize<Dictionary<string,int>>(File.ReadAllText(args[0]))!;
foreach (var file in files.Keys.Where(f => f.EndsWith(".cs"))) {
    var root = CSharpSyntaxTree.ParseText(File.ReadAllText(file)).GetRoot();
    var effective = new SortedSet<int>();
    foreach (var token in root.DescendantTokens().Where(t => t.Span.Length > 0)) {
        var span = token.GetLocation().GetLineSpan();
        for (int i=span.StartLinePosition.Line; i<=span.EndLinePosition.Line; ++i) effective.Add(i+1);
    }
    var findings = new List<object>();
    var methods = new List<object>();
    foreach (var node in root.DescendantNodes().Where(n => n is TypeDeclarationSyntax or BaseMethodDeclarationSyntax or CatchClauseSyntax)) {
        var span=node.GetLocation().GetLineSpan();
        var start=span.StartLinePosition.Line+1;
        var end=span.EndLinePosition.Line+1;
        var owner=string.Join(".",node.AncestorsAndSelf().OfType<TypeDeclarationSyntax>().Reverse().Select(t=>t.Identifier.ValueText));
        if (node is ClassDeclarationSyntax cls) {
            int n=cls.Members.OfType<MethodDeclarationSyntax>().Count();
            if(n>20) findings.Add(new {rule="class-methods",start,end,value=n,symbol=owner});
        } else if (node is BaseMethodDeclarationSyntax method) {
            var symbol=owner+"."+(method is MethodDeclarationSyntax m ? m.Identifier.ValueText : method.Kind().ToString())
                +"("+string.Join(",",method.ParameterList.Parameters.Select(p=>p.Type?.ToString()))+")";
            methods.Add(new {start,end,symbol});
            int n=effective.GetViewBetween(start,end).Count;
            if(n>100)findings.Add(new {rule="method-lines",start,end,value=n,symbol});
        } else if (node is CatchClauseSyntax c) {
            var rule=c.Block.Statements.Count==0?"empty-catch":
                c.Block.Statements.Count==1 && c.Block.Statements.First() is ReturnStatementSyntax or ContinueStatementSyntax or BreakStatementSyntax ? "catch-exit":null;
            if(rule!=null)findings.Add(new {rule,start,end,value=0,symbol=owner});
        }
    }
    Console.WriteLine(JsonSerializer.Serialize(new {file,effective,methods,findings}));
}
