# bash completion for pdbackup
_pdbackup() {
    local cur prev words cword split
    _init_completion -s 2>/dev/null || {
        cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD - 1]}
        words=("${COMP_WORDS[@]}") cword=$COMP_CWORD
    }
    case $prev in
        -c | --config | --password-file) COMPREPLY=($(compgen -f -- "$cur")); return ;;
        -t | --target | --repository) COMPREPLY=($(compgen -d -- "$cur")); return ;;
        -p | --profile | --max-depth | -i | --include | --remote | --sample) return ;;
    esac
    case $prev in
        --sort) COMPREPLY=($(compgen -W "name size time extension none" -- "$cur")); return ;;
        --type) COMPREPLY=($(compgen -W "f d l" -- "$cur")); return ;;
    esac
    local commands="init run backup sync list restore verify prune status schedule config doctor"
    local opts="--config --profile --dry-run --quiet --verbose --yes --system --json --help --version"
    local command="" sub="" i
    for ((i = 1; i < cword; i++)); do
        case ${words[i]} in
            -*) ;;
            *) if [[ -z $command ]]; then command=${words[i]}; else sub=${words[i]}; fi ;;
        esac
    done
    case $command in
        init) opts+=" --recovery-saved" ;;
        run) opts+=" --if-due" ;;
        sync) opts+=" --reconcile" ;;
        list) opts+=" --long --human-readable --sort-size --sort-time --sort-extension --unsorted --sort --reverse --group-directories-first --directory --max-depth --type" ;;
        restore) opts+=" --target --include --overwrite --from-remote --remote --repository --password-file" ;;
        verify) opts+=" --sample" ;;
        config) [[ $sub == show ]] && opts+=" --origin" ;;
    esac
    if [[ $cur == -* ]]; then
        COMPREPLY=($(compgen -W "$opts" -- "$cur"))
    elif [[ -z $command ]]; then
        COMPREPLY=($(compgen -W "$commands" -- "$cur"))
    elif [[ $command == config && -z $sub ]]; then
        COMPREPLY=($(compgen -W "init check show path" -- "$cur"))
    elif [[ $command == schedule && -z $sub ]]; then
        COMPREPLY=($(compgen -W "install remove show" -- "$cur"))
    fi
}
complete -F _pdbackup pdbackup
