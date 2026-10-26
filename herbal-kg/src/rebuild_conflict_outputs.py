from finalize_conflict_review import main as review_main
from apply_conflict_resolution import main as resolve_main

if __name__ == '__main__':
    review_main()
    resolve_main()
    print('rebuild complete')
