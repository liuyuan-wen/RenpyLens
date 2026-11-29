"""Finite FES script analysis shared by current capture and route prediction."""
import re
from .script_expression import expression, UnknownExpression

def fes_expression(source, variables, macros):
    # Backslash denotes a local variable; $ denotes the global flag array.
    # Replace lexical tokens only, preserving quoted captions.
    pattern = r'''"(?:\\.|[^"\\])*"|\$\w+|\\\w+|@|&&|\|\||!(?!=)|\b[A-Za-z_]\w*\b'''
    def replace(match):
        token = match[0]
        if token.startswith('"'): return token
        if token in {'&&','||','!','@'}:
            return {'&&':' and ','||':' or ','!':' not ','@':'object_index'}[token]
        if token[0] in '$\\':
            name = token[1:]
            number = name if name.isdigit() else macros.get(name)
            if not isinstance(number, (str,int)) or not str(number).isdigit():
                raise UnknownExpression(token)
            return ('v' if token[0]=='$' else 'l')+str(number)
        if token in macros: return str(macros[token])
        return token
    return expression(re.sub(pattern,replace,source),variables,lua=False)


class FesAnalysis:
    def __init__(self, data):
        self.macros, self.labels = data['macros'], data['labels']
        visual = {'pos','disp','enable','setid','blend','pBase','pDepth','pVram',
                  'pScale','pRot','motMove','motRot','motScale','motFade',
                  'motFade2','mcMove','mcRot','mcScaleCos','mcScaleSin','mcFade',
                  'mcMoveSt','motAMove1','motAMove2','motAMove3',
                  'motAScale1','motAScale2','motAScale3','motARot1','motARot2',
                  'motARot3','motBase'}
        self.visual_commands = set(visual)
        for fields in data['subcommands']:
            if len(fields) >= 3:
                if fields[2] in visual: self.visual_commands.add(fields[1])
                else: self.visual_commands.discard(fields[1])

    def branch(self, button, index, variables, local_variables=None):
        """Return flags after a proven FES exit, or an incomplete boundary."""
        state = dict(variables)
        state.update(local_variables or {})
        state['object_index'] = index
        label, cursor, stack, seen = button+'.PUSH_L', 0, [], set()
        conditions = []
        def result(complete, reason):
            return dict(complete=complete,stop_reason=reason,
                        variables={k:v for k,v in state.items() if k.startswith('v')})
        while True:
            marker=(label,cursor,tuple(sorted((k,str(v)) for k,v in state.items())),
                    tuple((a,b,tuple(c)) for a,b,c in stack))
            if marker in seen: return result(False,'fes_cycle')
            seen.add(marker)
            if len(seen)>4096: return result(False,'fes_budget')
            lines=self.labels.get(label)
            if lines is None: return result(False,'fes_dynamic_destination')
            if cursor>=len(lines):
                if not stack: return result(False,'fes_no_exit')
                label,cursor,conditions=stack.pop();continue
            command=lines[cursor];cursor+=1
            if command.startswith('if ' ) or command.startswith('if('):
                parent=all(conditions)
                try: value=bool(fes_expression(command[2:].strip(),state,self.macros)) if parent else False
                except UnknownExpression: return result(False,'fes_dynamic_condition')
                conditions.append(value);continue
            if command=='else':
                if conditions: conditions[-1]=not conditions[-1]
                continue
            if command=='endif':
                if conditions: conditions.pop()
                continue
            if not all(conditions):continue
            assignment=re.fullmatch(r'([$\\]\w+)\s*(=|\+=|-=)\s*(.+)',command)
            if assignment:
                target=assignment[1]
                number=target[1:] if target[1:].isdigit() else self.macros.get(target[1:])
                if number is None:return result(False,'fes_dynamic_assignment')
                key=('v' if target[0]=='$' else 'l')+str(number)
                try:
                    value=fes_expression(assignment[3],state,self.macros)
                    if assignment[2]!='=':value=state[key]+value*(1 if assignment[2]=='+=' else -1)
                    state[key]=value
                except (UnknownExpression,KeyError):return result(False,'fes_dynamic_assignment')
                continue
            op,_,args=command.partition(' ')
            if op in {'next','call'}:
                if op=='call':stack.append((label,cursor,list(conditions)))
                label,cursor,conditions=args.strip(),0,[]
            elif op=='return':
                if not stack:return result(False,'fes_no_exit')
                label,cursor,conditions=stack.pop()
            elif op=='exit':
                try:state['exit_code']=fes_expression(args or '0',state,self.macros)
                except UnknownExpression:return result(False,'fes_dynamic_exit')
                return result(True,'fes_exit')
            elif op in {'wait','baseimg','keyskip'}:
                continue
            elif args.split(' ',1)[0] in self.visual_commands:
                continue
            else:
                return result(False,'fes_dynamic_command')
