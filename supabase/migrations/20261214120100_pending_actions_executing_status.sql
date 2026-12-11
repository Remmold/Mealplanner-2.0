-- Accepting a card first claims it (status 'executing') so a second accept of
-- the same card finds it taken and never runs it twice.

alter table hearth.pending_actions
    drop constraint if exists pending_actions_status_check;

alter table hearth.pending_actions
    add constraint pending_actions_status_check
        check (status in ('pending', 'executing', 'accepted', 'rejected', 'failed'));
