// Labels are seeded into the backend-editable translation dictionary by profile_migration.py.
// This file contains types shared by profile components, not an independent text catalogue.
export type Reauthentication={current_password:string;current_code:string};
export type ProfileDetails={name:string;phone:string;job_title:string;bio:string;country_code:string;city:string;address:string;postal_code:string;language:string;timezone:string};
export const blankProof:Reauthentication={current_password:'',current_code:''};