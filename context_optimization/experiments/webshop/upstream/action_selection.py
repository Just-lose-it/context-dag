def action_selection(actions, prompt, init_prompt):
    def edit_act(action):
        return action.strip()
    def perform_step_ahead(action, prmpt):
            nxt_action = edit_act(llm(init_prompt + prompt + f' {action}\nOK.\n>', k=1, stop=['\n']))
            return nxt_action
    #preprocessing
    actions = [edit_act(action) for action in actions]
    think_count = [1 if action.startswith('think') else 0 for action in actions]
    think_count = sum(think_count)
    if think_count < len(actions)//2:
        if args.verbose: print(f'Generated: {actions}')
        if args.score == 'majority': action = max(set(actions), key=actions.count)
        else: action = score_select(actions, prompt, init_prompt, args.score)
    else:
        # majority of actions require thinking, perform lookahead:
        lookup = []
        next_acts = []
        act_strs = []
        for a, action in enumerate(actions):
            if action.startswith('think'):
                act_str = f' {action}\nOK.\n>'
                next_action = perform_step_ahead(action, prompt + act_str)
                tpat = 0
                while next_action.startswith('think') and tpat < 2:
                    action = next_action
                    act_str += f' {action}\nOK.\n>'
                    next_action = perform_step_ahead(action, prompt + act_str)
                    tpat += 1
                act_strs.append(act_str)
                next_acts.append(next_action)
        if args.verbose: print(f'Generated: {act_strs}')
        if args.verbose: print(f'Leads to: {next_acts}')
        if args.score == 'majority': next_action = max(set(next_acts), key=next_acts.count)
        else: next_action = score_select(next_acts, act_strs, init_prompt, args.score)
        prompt += act_strs[next_acts.index(next_action)]
        action = next_action
    if args.verbose: print('Selecting: ', action)
    return action, prompt
        

