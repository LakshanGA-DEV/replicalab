# Roles and permissions

| | Viewer | Reviewer | Researcher | Administrator | Owner |
|---|:-:|:-:|:-:|:-:|:-:|
| Read everything in the project, download reports | ● | ● | ● | ● | ● |
| Comment | | ● | ● | ● | ● |
| Submit reviews | | ● | | ● | ● |
| Add papers, data and code, correct the methodology, plan, lock criteria, create reports | | | ● | ● | ● |
| Approve and cancel experiments | | | ● | ● | ● |
| Invite people, change roles and settings | | | | ● | ● |
| Delete the project | | | | | ● |

The table is `PROJECT_CAPABILITIES` in `services/access.py`. Each role is tested over HTTP (`test_roles`).

- A person sees a project as a member, or as owner or administrator of its organization. Other
  members of the organization do not see it. Nothing is public.
- Nobody can give a role above their own or change a person above them.
- The last owner can neither leave nor be demoted.
- Removing a person takes effect with the next request.
- An invitation belongs to an email address and is accepted in the application. No mail is sent.
- The interface hides what a role may not do. The server decides in every case.
- Researchers can approve their own experiments. Teams that want two people can use a review request
  before the approval. The approval does not wait for it.
